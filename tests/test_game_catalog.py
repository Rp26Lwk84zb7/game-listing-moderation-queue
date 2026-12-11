from src.game_catalog import GameCatalogService, SourceRequest
from src import game_catalog


class FakeInfrai:
    def __init__(self) -> None:
        self.published = []

    def scrape(self, url: str) -> dict:
        if "community" in url:
            return {"listings": [{"id": "asset-7", "title": "Map kit", "player_asset": True}]}
        return {"listings": [{"id": "quiet-2", "title": "Patch notes"}]}

    def publish(self, queue: str, payload: dict) -> None:
        self.published.append((queue, payload))


def test_player_asset_enters_moderation_while_quiet_listing_does_not() -> None:
    fake = FakeInfrai()
    result = GameCatalogService(fake).collect(
        [
            SourceRequest("community", "https://source/community"),
            SourceRequest("events", "https://source/events"),
        ]
    )

    assert [item.listing_id for item in result.moderation] == ["asset-7"]
    assert result.moderation[0].reason == "player_asset"
    assert fake.published == [("game-moderation", {"listing_id": "asset-7", "reason": "player_asset"})]


def test_entrypoint_collects_configured_sources(monkeypatch, capsys) -> None:
    fake = FakeInfrai()
    monkeypatch.setenv("INFRAI_API_KEY", "test-key")
    monkeypatch.setattr(game_catalog, "InfraiClient", lambda key: fake)
    monkeypatch.setattr("sys.argv", [
        "game_catalog", "--source", "community=https://source/community",
        "--source", "events=https://source/events",
    ])

    game_catalog.main()

    import json
    result = json.loads(capsys.readouterr().out)
    assert [listing["source_name"] for listing in result["listings"]] == ["community", "events"]
    assert [listing["listing_id"] for listing in result["listings"]] == ["asset-7", "quiet-2"]
