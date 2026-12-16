# Pelyr OPEN-AIS optional integration

Checked: 16 December 2026. This is an optional second-source integration, not
an active production feed. No API key has been added and no live Pelyr connection
has been tested.

## Why it is a candidate

Pelyr publishes an application-based Community plan for open-source projects,
researchers, educators and non-profits. Its published plan includes worldwide
stream area, unlimited bounding boxes, up to 500 MMSIs and 10 HTTPS API requests
per minute. Access is discretionary, granted for up to 12 months and may be
renewed. Commercial use requires a separate project agreement.

The actual account limits arrive in the WebSocket `welcome` frame. DarkFleet
reads those limits at runtime and refuses a worldwide subscription unless the
provider explicitly reports an unlimited area allowance.

## Legal and data-handling restrictions

- Pelyr's own data licence (frame licence id `1`, `LicenseRef-Pelyr-2.0`)
  does not permit data to be passed on. Free-plan stream data is non-commercial
  only.
- Third-party source licences are separate. Every frame carries a licence id;
  its attribution comes from `welcome.sources[]`. DarkFleet preserves both.
- Licence id `0` means no licence is on file. The adapter rejects it.
- The adapter writes positions only to `data/private/`, which is gitignored.
  Do not commit, upload, display or redistribute these positions unless Pelyr
  and the relevant upstream source licences expressly permit that use.
- Obtain written permission for the exact public DarkFleet use before showing
  Pelyr-sourced vessel positions or position-derived public outputs.

## Stream behaviour

- Endpoint: `wss://stream.pelyr.com/v1/stream`.
- Key: `PELYR_API_KEY`, held server-side only.
- Use `rx_ts` as observation time; `ingest_ts` is provider ingestion time.
- Read `welcome.limits`, `welcome.key.scope` and `welcome.sources`.
- A global subscription is attempted only when
  `bbox_area_km2_per_account = 0` (zero means unlimited). Otherwise supply a
  bounded area or MMSI watchlist.
- Missed messages are not replayed after reconnect. Heartbeat `feed`,
  `dropped` and `lag_ms` are retained in the status output.
- Default position filter is AIS message types 1, 2, 3, 18 and 19. Static
  messages (5 and 24) require a separate MMSI-scoped subscription.

## Local bounded test

Install the existing optional AIS dependency:

```bash
python -m pip install -e ".[ais-live]"
```

Set `PELYR_API_KEY` in a private environment, then run:

```bash
PYTHONPATH=src python -m darkfleet.ais_pelyr \
  --duration-seconds 60 \
  --max-events 10000 \
  --output data/private/pelyr_positions.jsonl \
  --status-output data/private/pelyr_status.json
```

If access is bounded, supply `--bbox west,south,east,north`. For an
MMSI-only watchlist, supply `--mmsi 230123456,230123457`.

## Current status and user dependency

The adapter and synthetic contract tests are prepared. Operational activation
requires the account owner to request Pelyr Community access for DarkFleet and,
if public vessel positions or derived public alerts are intended, obtain written
permission for that exact use. Add an approved key to a GitHub Actions secret
named `PELYR_API_KEY` only after access is granted. Never paste the key into
chat or commit it to the repository.

## Official references

- Pricing and Community access: https://dashboard.pelyr.com/pricing/
- Stream overview: https://dashboard.pelyr.com/en/docs/stream/
- Stream protocol and licence handling: https://dashboard.pelyr.com/en/docs/stream/protocol/
- HTTPS API source and licence directory: https://dashboard.pelyr.com/en/docs/api/
- Pelyr data licence: https://pelyr.com/pelyr-data-license
