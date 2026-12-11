from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE_URL = "https://api.infrai.cc/v1"


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int) -> None:
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiClientProtocol(Protocol):
    def scrape(self, url: str) -> dict[str, Any]:
        raise NotImplementedError

    def publish(self, queue: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError


class InfraiClient:
    def __init__(self, key: str, base_url: str = BASE_URL) -> None:
        self.key = key
        self.base_url = base_url.rstrip("/")

    def _request(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        encoded = json.dumps(body).encode("utf-8")
        idempotency_key = str(uuid.uuid4())
        for attempt in range(4):
            request = Request(
                f"{self.base_url}{path}",
                data=encoded,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self.key}",
                    "Content-Type": "application/json",
                    "X-Idempotency-Key": idempotency_key,
                },
            )
            try:
                with urlopen(request, timeout=30) as response:
                    status = response.status
                    raw = response.read()
                    retry_after = None
            except HTTPError as error:
                status = error.code
                raw = error.read()
                retry_after = error.headers.get("Retry-After")
            except URLError as error:
                if attempt == 3:
                    raise RuntimeError(f"transport error: {error.reason}") from error
                time.sleep(2**attempt)
                continue
            envelope = json.loads(raw.decode("utf-8"))
            if status == 429:
                delay = float(retry_after) if retry_after else 2**attempt
                time.sleep(delay)
                continue
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(str(error.get("code", "unknown")), error, status)
            return envelope.get("data") or {}
        raise RuntimeError("request retry budget exhausted")

    def scrape(self, url: str) -> dict[str, Any]:
        return self._request("/web/scrape", {"url": url, "format": "markdown"})

    def publish(self, queue: str, payload: dict[str, Any]) -> None:
        self._request("/queue/publish", {"queue": queue, "payload": payload})


@dataclass(frozen=True)
class SourceRequest:
    source_name: str
    url: str


@dataclass(frozen=True)
class GameListing:
    listing_id: str
    title: str
    source_name: str
    player_asset: bool
    live_event: bool
    moderation_signal: bool


@dataclass(frozen=True)
class ModerationItem:
    listing_id: str
    reason: str


@dataclass(frozen=True)
class CatalogRun:
    listings: list[GameListing]
    moderation: list[ModerationItem]


def listing_from_payload(source: SourceRequest, payload: dict[str, Any]) -> GameListing:
    return GameListing(
        listing_id=str(payload["id"]),
        title=str(payload["title"]),
        source_name=source.source_name,
        player_asset=bool(payload.get("player_asset", False)),
        live_event=bool(payload.get("live_event", False)),
        moderation_signal=bool(payload.get("moderation_signal", False)),
    )


def moderation_reason(listing: GameListing) -> str | None:
    if listing.player_asset:
        return "player_asset"
    if listing.live_event:
        return "live_event"
    if listing.moderation_signal:
        return "moderation_signal"
    return None


class GameCatalogService:
    def __init__(self, client: InfraiClientProtocol, queue: str = "game-moderation") -> None:
        self.client = client
        self.queue = queue

    def collect(self, sources: list[SourceRequest]) -> CatalogRun:
        listings: list[GameListing] = []
        moderation: list[ModerationItem] = []
        for source in sources:
            response = self.client.scrape(source.url)
            raw_listings = response.get("listings", [response])
            for raw in raw_listings:
                listing = listing_from_payload(source, raw)
                listings.append(listing)
                reason = moderation_reason(listing)
                if reason:
                    item = ModerationItem(listing.listing_id, reason)
                    moderation.append(item)
                    self.client.publish(self.queue, asdict(item))
        return CatalogRun(listings, moderation)


def parse_source(value: str) -> SourceRequest:
    name, separator, url = value.partition("=")
    if not separator or not name.strip() or not url.startswith(("https://", "http://")):
        raise argparse.ArgumentTypeError("source must be NAME=http(s)://URL")
    return SourceRequest(name.strip(), url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect game listings from configured sources.")
    parser.add_argument(
        "--source", type=parse_source, action="append", required=True,
        help="source NAME=http(s)://URL; repeat for multiple sources",
    )
    args = parser.parse_args()
    key = os.environ["INFRAI_API_KEY"]
    service = GameCatalogService(InfraiClient(key))
    result = service.collect(args.source)
    print(json.dumps(asdict(result), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
