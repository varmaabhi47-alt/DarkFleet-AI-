# TankTrack

A focused Strait of Hormuz ship-watching dashboard. TankTrack collects AIS position reports from Open Waters AIS and publishes a static map to GitHub Pages.

## What it does

- Displays vessel positions reported inside the Hormuz monitoring box on a map.
- Shows vessel MMSI, name/type when provided, speed, course and last report time.
- Identifies tanker AIS ship-type codes (80–89).
- Refreshes the public dashboard from the latest published snapshot.
- Uses GitHub Actions for bounded collection and GitHub Pages for static hosting.

## GitHub-only hosting

The `.github/workflows/hormuz-pages.yml` workflow is scheduled every five minutes and can also be started manually from the Actions tab. Each run connects to Open Waters for a bounded 210-second collection window, writes `site/data/latest.json`, and deploys the static `site/` dashboard to GitHub Pages.

**This is periodic snapshot monitoring, not a permanently connected live server.** GitHub Actions runners are temporary and do not keep WebSocket connections open between runs. The page refreshes every minute, but new AIS data is normally available only after a collection run finishes; GitHub may delay scheduled runs. It is not second-by-second tracking and it can miss short-lived movements between collection windows.

To enable deployment, open the repository's **Settings → Pages** and set the build/deployment source to **GitHub Actions**. After the workflow runs successfully, the dashboard is published at:

`https://varmaabhi47-alt.github.io/DarkFleet-AI-/`

No VPS, external database, paid host or API key is required for the anonymous provider tier.

## AIS provider and limits

TankTrack connects to `wss://ais.openwaters.io/v1/stream` and requests an initial snapshot. Anonymous access is non-commercial and has provider-defined limits, including up to 10 MMSIs per subscription. Coverage and freshness depend on upstream receivers. A missing vessel report is not evidence that the ship is absent. Review the [Open Waters AIS API documentation](https://openwaters.io/api/ais/) and [pricing/limits](https://openwaters.io/ais/pricing/) before redistributing data or using the service commercially.

An optional `OPENWATERS_API_KEY` GitHub Actions secret can be configured if you have a permitted personal token. Do not commit tokens. The anonymous path works without it.

## Local development (optional)

Python 3.11+:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

To run the bounded collector locally:

```bash
python -m tanktrack.github_collector
```

The legacy local SQLite/API mode remains available through `tanktrack init-db`, `tanktrack stream`, and `tanktrack serve`, but it is not required for GitHub Pages hosting.

## Data interpretation

AIS is incomplete by nature. Positions can be delayed, missing or inaccurate. The map shows received AIS reports only; it does not certify vessel identity or prove that all ships in the Strait are visible. Vessel type is based on AIS-reported ship-type codes.

## Attribution and license

AIS data is provided by [Open Waters AIS](https://openwaters.io/ais/). Preserve provider attribution and comply with its data terms. Original TankTrack code is provided under the MIT License; see [LICENSE](LICENSE).
