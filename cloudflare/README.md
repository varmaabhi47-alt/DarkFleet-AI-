# TankTrack on Cloudflare

The production dashboard is deployed as the `tanktrack-hormuz` Cloudflare Worker.

- Public dashboard: https://tanktrack-hormuz.varmaabhi47.workers.dev/
- Health endpoint: https://tanktrack-hormuz.varmaabhi47.workers.dev/api/health
- Data endpoint: https://tanktrack-hormuz.varmaabhi47.workers.dev/api/vessels
- D1 database: `tanktrack-hormuz`
- Scheduled collection: every five minutes
- Each collection opens an Open Waters AIS WebSocket for up to 210 seconds.
- The Worker stores the latest position per MMSI in D1 and serves the dashboard/API.
- Monitoring area: Strait of Hormuz only.

## Deploy configuration

The Worker source is `worker.js`. Its D1 schema is `schema.sql`.
The deployed Worker is bound to D1 using the `DB` binding and has a
five-minute Cron Trigger. The current deployment was uploaded through the
Cloudflare API. Keep credentials out of Git; use Cloudflare secrets for any
future provider token.

## Limitations

Open Waters anonymous access is non-commercial and provider-limited (including
a maximum of 10 MMSIs per subscription). AIS coverage is incomplete and may
be delayed. The map does not prove that unlisted vessels are absent. Cloudflare
Cron collection is periodic, not a permanently connected AIS stream.
