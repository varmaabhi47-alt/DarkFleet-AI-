# TankTrack

A focused Strait of Hormuz ship-watching dashboard. TankTrack collects AIS
position reports from Open Waters AIS, stores the latest vessel positions in
Cloudflare D1, and serves a live-updating map from Cloudflare Workers.

## What it does

- Displays AIS-reported vessel positions in the Strait of Hormuz monitoring box.
- Shows vessel MMSI, name/type when provided, speed, course and last report time.
- Identifies tanker AIS ship-type codes (80–89).
- Refreshes the dashboard every 30 seconds from the latest Cloudflare D1 snapshot.
- Collects AIS data on a five-minute Cloudflare Cron Trigger.

## Production dashboard

https://tanktrack-hormuz.varmaabhi47.workers.dev/

The Worker API is available at `/api/health` and `/api/vessels`.
Implementation and deployment details are in [cloudflare/README.md](cloudflare/README.md).

## AIS provider and limitations

TankTrack connects to `wss://ais.openwaters.io/v1/stream` and requests an initial
snapshot. Anonymous access is non-commercial and provider-limited, including
up to 10 MMSIs per subscription. Coverage and freshness depend on upstream
receivers. A missing vessel report is not evidence that a ship is absent.
Review the [Open Waters AIS API documentation](https://openwaters.io/api/ais/)
and [pricing/limits](https://openwaters.io/ais/pricing/) before redistributing
data or using the service commercially.

No paid host or API key is required for the anonymous provider tier. The
Cloudflare Worker and D1 deployment uses the account's available free quotas;
monitor usage and provider terms.

## Local development

Python 3.11+:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

The legacy local SQLite/API mode remains available through the TankTrack CLI.
It is not required for the Cloudflare-hosted dashboard.

## Data interpretation

AIS is incomplete by nature. Positions can be delayed, missing or inaccurate.
The map shows received AIS reports only; it does not certify vessel identity
or prove that all ships in the Strait are visible. Vessel type is based on
AIS-reported ship-type codes.

## Attribution and license

AIS data is provided by [Open Waters AIS](https://openwaters.io/ais/).
Preserve provider attribution and comply with its data terms. Original
TankTrack code is provided under the MIT License; see [LICENSE](LICENSE).
