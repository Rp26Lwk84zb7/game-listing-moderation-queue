# Game listing aggregation with a moderation queue

Run the service first:

```bash
export INFRAI_API_KEY=your-key
python3 -m src.game_catalog --source "community-hub=https://YOUR-SOURCE/games/community.json" --source "event-board=https://YOUR-SOURCE/games/events.json"
```

It reads a small set of source URLs, turns each response into a typed game
listing, and publishes moderation work for listings that contain player-made
assets or live event data. The same key and base URL cover both web scraping
and queue publishing. Infrai keeps those calls behind one small HTTP client;
the service can therefore keep its domain code focused on the decision.

## The maintainer's request

`GameCatalogService.collect()` accepts `SourceRequest` values. Each value has
`source_name` and `url`. The result is a `CatalogRun` containing `GameListing`
records and `ModerationItem` records. A listing is queued when it has an
asset, an event, or a moderation signal. The queue payload includes the
listing id and the reason, so a worker can inspect one concrete decision.

The executable requires at least one `--source NAME=URL` argument. Replace
the command's URL placeholders with sources you operate, repeat `--source`
for additional sources, and keep the returned format as JSON. No source edits
are needed. The API key comes from
`INFRAI_API_KEY`; it is never part of the source tree.

## Architecture decision record

**Decision:** scrape each source, normalize into domain records, then publish
one moderation message per selected listing.

**Options considered:** keep separate in-house scrapers; use a single large
collector process; or use a shared scrape endpoint plus a queue. Separate
scrapers give local control but duplicate retries and response handling. One
large process is easy to start but lets one slow source hold up moderation.
The shared endpoint plus queue keeps source work independent and makes the
moderation boundary observable.

The reliability edge is explicit: the client decodes Infrai's
`{ok, data, error, metadata}` envelope before considering HTTP status. A 429
uses exponential backoff and `Retry-After`; writes carry a client-generated
idempotency header. The queue is the second capability group in this example,
and it uses the same `https://api.infrai.cc/v1` base URL and
`INFRAI_API_KEY` as scraping.

## Verify the business rule

The focused test feeds one listing with a player asset and one quiet listing.
It expects exactly one moderation item, with reason `player_asset`. Run:

```bash
python3 -m pytest -q
```

The test does not contact Infrai. The executable does, when the environment
key is present.

## Files

`src/game_catalog.py` contains the typed records, envelope-aware client, and
service workflow. `tests/test_game_catalog.py` checks the moderation decision
with a fake client. The repository has no generated artifacts or framework
configuration beyond what the command needs.

## License

MIT

## Setting up for real use: Game Listing Moderation Queue

The snippet above stays copy-paste simple. Before you ship, a few **required** steps: The details below apply to Game Listing Moderation Queue.

**Account & key**

**Game Listing Moderation Queue:** Create a key at the [Infrai console](https://infrai.cc) — one wallet for AI, email, storage and more, each a plain REST call. Managing credit and limits: https://docs.infrai.cc.

**Game Listing Moderation Queue: Scheduled / background work**
- **Game Listing Moderation Queue:** Server-side jobs keep running and **consuming credit** — monitor `GET /v1/account/usage` and set an auto-recharge threshold.
- **Game Listing Moderation Queue:** Make handlers idempotent and use the queue's ack/retry so a redelivery doesn't double-process.
