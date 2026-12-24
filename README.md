# TankTrack

Open-source vessel geofence monitoring with an initial focus on oil-tanker traffic through the Strait of Hormuz. The codebase is rebuilt independently around the public TankTrack concept; it does not copy source files from `truflation/tanktrack`.

## What it does

- Ingests AIS position reports from AISStream.io (free account/key required).
- Classifies vessels by AIS ship-type code, including tankers.
- Tracks region entry/exit, anchored/resumed state and exit direction.
- Persists vessel metadata, current state and append-only transitions in SQLite.
- Marks vessels stale after a configurable observation gap rather than silently treating old positions as live.
- Exposes a small JSON API for current state.

## Current scope and limitations

- Default region is the Strait of Hormuz. A preliminary Malacca bounding polygon is included as an extension example; it is not a navigationally certified boundary.
- AIS coverage depends on receiver availability and the upstream provider. Missing AIS reports are not proof of spoofing or suspicious activity.
- This version does not provide global continuous coverage, historical IMF PortWatch ingestion, sanctions screening, ownership resolution or satellite imagery.
- The API and stream worker are designed to run on a persistent machine. GitHub Pages alone cannot host a persistent WebSocket consumer; a free always-on host or local machine is required. GitHub Actions is used for CI only, not as a pretend 24/7 server.
- No live data is bundled in the repository. Counts remain empty until a feed is configured and actually running.

## Quick start (Python 3.11+)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# Add your AISStream key to .env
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

See [`.env.example`](.env.example). AISStream is an external free-tier dependency, not a guaranteed service-level feed. Never commit API keys or the SQLite database.

## Validation

```bash
pytest -q
```

Tests cover polygon inclusion, direction classification, transition state changes and stale-vessel marking. They do not certify AIS completeness or real-world vessel identity.

## Reference and attribution

The feature concept and initial requirements were informed by [truflation/tanktrack](https://github.com/truflation/tanktrack). This repository's implementation is newly authored and does not copy its source code. The upstream README states MIT, but a license file was not verified in the upstream repository at review time; no upstream code is redistributed here.

## License

This repository's original code is provided under the MIT License. See [LICENSE](LICENSE).
