# TankTrack

Open-source vessel geofence monitoring with an initial focus on oil-tanker traffic through the Strait of Hormuz. The codebase is independently implemented around the TankTrack concept.

## What it does

- Ingests live AIS events from **Open Waters AIS** over its native WebSocket API.
- Works without registration or an API key using Open Waters' anonymous, non-commercial tier.
- Optionally accepts an `OPENWATERS_API_KEY` personal token to raise free non-commercial limits.
- Classifies vessels by AIS ship-type code, including tankers.
- Tracks region entry/exit, anchored/resumed state and exit direction.
- Persists vessel metadata, current state and append-only transitions in SQLite.
- Marks vessels stale after a configurable observation gap rather than silently treating old positions as live.
- Exposes a small JSON API and local dashboard.

## Data provider and free-tier limits

TankTrack connects to `wss://ais.openwaters.io/v1/stream`. No key is required for anonymous use. The published anonymous limits are 2 concurrent streams per network address, 20 messages/second per stream, 100 square degrees per subscription, and up to 10 MMSIs per subscription. A free personal token raises the limits to 50 messages/second and 400 square degrees. Personal access is for non-commercial use. See the [Open Waters AIS API documentation](https://openwaters.io/api/ais/) and [pricing/limits](https://openwaters.io/ais/pricing/).

The native v1 stream sends an initial `welcome` frame followed by `event` frames. Each event carries the AIS message type in `msg_type`, the packet fields in `message`, and normalized position/time fields such as `lat`, `lon`, and `time`. TankTrack consumes this native format rather than requiring the compatibility endpoint's API key.

Open Waters requires a descriptive User-Agent; TankTrack sends one automatically. If you add a personal token, keep it in your local `.env` file and never commit it.

## Current scope and limitations

- Default region is the Strait of Hormuz. A preliminary Malacca bounding polygon is included as an extension example; it is not a navigationally certified boundary.
- AIS coverage depends on receiver availability and the upstream provider. Open Waters currently aggregates multiple sources and documents its source attribution; coverage and freshness vary by region. Missing AIS reports are not proof of spoofing or suspicious activity.
- Anonymous/personal free tiers are non-commercial. This project does not include global continuous coverage, sanctions screening, ownership resolution or satellite imagery.
- The API, dashboard and stream worker are designed to run on a persistent machine. GitHub Pages alone cannot host a persistent WebSocket consumer; a free always-on host or local machine is required. GitHub Actions is used for CI only, not as a pretend 24/7 server.
- No live data is bundled in the repository. Counts remain empty until the stream worker is actually running.

## Quick start (Python 3.11+)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# No API key is required for anonymous non-commercial access.
tanktrack init-db
tanktrack db-check
tanktrack stream
```

In another terminal:
```bash
tanktrack state
tanktrack serve
curl http://127.0.0.1:8088/state
```

Set `TANKTRACK_REGION=malacca` to use the included Malacca test region. Add and validate new polygons in `src/tanktrack/regions.py` before enabling them.

## API

- `GET /health` — process health
- `GET /state` — region totals, active vessel types and recent transitions

## Configuration

See [`.env.example`](.env.example). An Open Waters personal token is optional. Never commit API keys or the SQLite database.

## Validation

```bash
pytest -q
```

Tests cover polygon inclusion, direction classification, transition state changes, stale-vessel marking and Open Waters event normalization. They do not certify AIS completeness or real-world vessel identity.

## Attribution

AIS data is provided by [Open Waters AIS](https://openwaters.io/ais/). Preserve the provider's attribution and source-specific data terms when displaying or redistributing data.

## License

This repository's original code is provided under the MIT License. See [LICENSE](LICENSE).
