# Strict-zero-cost AIS acquisition plan

Checked: 2026-12-16. This plan is deliberately conservative: no paid feed, paid API, paid hosting, or card-required service may be introduced.

## Candidate: Open Waters AIS

- WebSocket: `wss://ais.openwaters.io/v1/stream`
- Anonymous access is documented as free for non-commercial use; no account or API token is required for a basic subscription.
- The network combines public national feeds, partner feeds, and volunteer receivers, deduplicates events, and retains source attribution.
- Anonymous tier limits documented on 2026-12-16: 2 concurrent streams per address, 20 messages/second per stream, 100 square degrees total subscribed area, 10 MMSIs, and 20 area/list queries per minute.
- Coverage and latency vary by receiver geography and upstream feed. This is a promising real-time regional source, not proof of complete worldwide AIS coverage.
- Commercial use is not included in anonymous/personal free access. Do not use it commercially unless the applicable contributor tier or separate permission clearly allows it.
- Preserve each event's `source`, `station`, `time`, `id`, `synthesized`, `mmsi`, `lat`, and `lon`. Deduplicate by event identity and timestamp, not message content ID alone. Do not treat synthesized snapshots as direct receiver observations.
- Position timestamps must come from position-report events; static AIS messages can carry forward stale coordinates.

## Strict-zero deployment strategy

1. First validate a single bounded test area using the anonymous WebSocket. Record welcome limits, observed event counts, source diversity, median/p95 latency, geographic bounds, and reconnect/error behaviour.
2. Only after a successful test, build a reconnecting collector that writes immutable observations to the existing normalized AIS pipeline. Keep credentials out of source control; the anonymous tier needs none.
3. Respect the 100-square-degree subscription cap. Do not rotate bounding boxes and then describe the resulting sample as simultaneous worldwide coverage.
4. Use GFW `public-global-presence:latest` as a separate global historical context layer, not as live positions. Its data is available only to approximately 96 hours ago and represents one hourly position per vessel in a gridded presence dataset.
5. Keep the dashboard explicit about source, coverage, last observation, age, and whether a position is live, delayed, or historical.
6. Evaluate volunteer receiver contribution only if the user independently has suitable receiver hardware, antenna placement, internet, and permission. Do not purchase hardware under the zero-cost constraint.

## What this does and does not solve

- It creates a no-subscription path to testing real-time AIS observations in covered regions.
- It does not establish a free, unbounded, worldwide live feed.
- Global live coverage remains a hard limitation under the current budget. DarkFleet must show uncovered areas as unknown, never as empty seas.
- Existing sanctions ingestion, IMO/MMSI validation, identity-history, relationship graph, and AIS anomaly modules should be connected to each accepted live observation. Existing GFW encounter, loitering, gap and dark-rendezvous records remain research indicators and must retain their source and latency.

## Acceptance test before enabling as a production source

- WebSocket connects without token and returns a `welcome` frame.
- Subscription stays within 100 square degrees and receives actual `event` frames.
- Each accepted event has a valid MMSI, usable position, timestamp, source and source URL/provenance mapping.
- Directly received and synthesized events are stored separately.
- A short disconnect/reconnect test proves snapshot recovery without silently inventing continuity.
- Tests confirm no paid service, secret, API key, or credit card is required.
- Dashboard labels the source as regional/coverage-limited until measured evidence supports any broader claim.

## References

- Open Waters AIS overview: https://openwaters.io/ais/
- Open Waters AIS API and limits: https://openwaters.io/api/ais/
- Open Waters network coverage: https://openwaters.io/ais/network
- Global Fishing Watch global vessel presence: https://globalfishingwatch.org/platform-update/global-ais-vessel-presence-dataset/
- Global Fishing Watch data caveats: https://api-doc.globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats
