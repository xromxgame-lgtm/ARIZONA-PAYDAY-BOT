# Arizona Payday 2.1

Original black-and-gold Telegram Mini App. Separate from the existing marketplace and legacy MoonLoader Lua client.

## What is implemented

- Mobile interface, original wolf, animation, navigation, 36 numbered servers, snowfall toggle.
- Telegram WebApp initData signature verification (no initDataUnsafe trust).
- Server-side profile, event subscriptions and AP balance in SQLite.
- Free spin (internal points only; no real-money prizes), server randomness and atomic 15-minute cooldown.
- Admin-only event publication, ingestion API with a separate key, duplicate suppression, filtered bot DMs and optional group delivery.
- Existing Lua script stays unchanged. No new polling consumer or webhook change.

## Local testing

```sh
pip install -r requirements-dev.txt
python -m unittest -v test_server
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

The static owner-only Sites preview is intentionally offline, uses browser storage and does **not** connect to Telegram. The production server requires Telegram initData and refuses real operations outside the bot. A user must launch/start the bot before Telegram will accept DMs.

## Deploy to an independent service

Set the build root to `payday-v2/` on the reviewed branch. Use a durable volume mounted at `/data` and set:

| Variable | Purpose |
|---|---|
| PAYDAY_BOT_TOKEN | Existing token for @payday_arz_bot; keep in a secret store, never Git |
| PAYDAY_DB_PATH | /data/payday.sqlite3 |
| PAYDAY_ADMIN_IDS | Comma-separated owner/admin Telegram numeric IDs |
| PAYDAY_INGEST_KEY | Optional independently generated secret for trusted PAYDAY sources |
| PAYDAY_GROUP_ID | Optional exact group ID after ownership and bot posting rights are verified |
| PAYDAY_WEBAPP_URL | Public HTTPS deployment URL, only for the one-time setup script |

Set the public service URL and check `/health`. When it is ready and the owner's token is confirmed, run `python configure_bot.py` from an authorized environment with the same token and public HTTPS URL. The script checks bot identity before changes, sets brand name, descriptions and mini app menu. It does not touch polling or webhook. The existing /start handler is preserved; the global chat menu opens the web app.

No live token, production database, actual group ID, topic configuration or PAYDAY feed has been verified. Do not deploy against an unrelated bot or replace an active Railway service.

## Event source

Use the owner's admin panel to publish an observed report, or configure a trusted game-client bridge to submit JSON to `POST /api/ingest`, authenticated via `X-Ingest-Key`. Example schema (illustrative only — do not send sample as a live event):

```json
{"source_id":"unique-real-report-id","server":32,"category":"payday","message":"Verified PAYDAY report"}
```

The source must supply a stable unique ID, genuine server and only confirmed event content. Categories: payday, business, auction, discount, case, stash, reward, news. All refer to confirmed public server reports. The legacy client currently sends to Telegram directly; transition to the ingestion endpoint is a separate integration step. The server does not guess a server, synthesize reports or claim continuous game monitoring.

Events are persisted before delivery. The response includes counts of sent and failed DMs and group send status. Unsuccessful sends are not automatically retried in this version; add a persistent delivery queue before high-volume production. No auto-grant of real gifts or paid VIP access. The app displays counts of received reports by category and time period (1, 7, 30 days), not player income or inferred server activity. `/api/events` supports category, days, limit and before ID for pagination; `/api/summary` reports actual stored counts and latest report time. A reused source ID with changed contents returns 409 rather than mislabeling a different report as a duplicate. The feed remains empty until reports arrive; an ingest key does not prove a live connection. Admin publication shows a confirmation and uses a stable source ID on retries. No production deployment or message sending was performed for this revision.

## Branding

See GROUP.md. Use the approved Arizona Payday avatar and original black-and-gold visual language. The former GOLDLINE avatar remains historical; do not apply it. Post actual updates only after confirming group and administrator access.

### Group setup

Once the existing group is identified and bot access verified, run `python configure_group.py` (read-only dry run). With the owner's intention confirmed, `python configure_group.py --apply --avatar /path/to/approved-arizona-payday.jpg` applies the description and approved avatar only to the exact group `Arizona Payday`. Existing unrelated groups are rejected. Add `--pin` once for the welcome post; `--topics` only for a forum with no existing duplicate topics. The script verifies the exact existing bot and permissions before mutating the existing group. It never deletes or creates a replacement group. Topic creation and pinning must not be blindly retried after a partial failure.

### Optional mobile browser regression

With Playwright and its Chromium browser installed (`pip install playwright && playwright install chromium`), run `python test_browser.py`. It uses an isolated temporary database and synthetic signed test identity, never a live token or Telegram messages. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` only if using a separately installed Chromium.

### Safe forum routing and activation

Default `PAYDAY_ENABLE_DELIVERY=0` stores submitted reports without sending any Telegram messages. Keep this value for previews and smoke tests. The actual owner must explicitly enable delivery after checking the configured bot, group membership, forum topic IDs and real data source. With `PAYDAY_ENABLE_DELIVERY=1`, startup checks @payday_arz_bot via getMe and, if a group is configured, verifies that the exact existing `Arizona Payday` supergroup is a forum and the bot can post. These are read-only checks; no test broadcasts. Set `PAYDAY_GROUP_TOPIC_IDS` to a JSON object containing every category (`payday`, `business`, `auction`, `discount`, `case`, `stash`, `reward`, `news`), each with its verified Telegram topic ID > 1. Categories may deliberately share a verified topic. No IDs are included in source control; use the deployment secret configuration. If the mapping is missing/invalid, startup rejects live delivery. If a topic becomes unavailable, that group delivery fails instead of falling back to General. No external message is sent when delivery is disabled; reports are not replayed automatically when it becomes enabled.
