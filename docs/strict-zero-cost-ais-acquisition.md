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


## Provider re-check: 2026-12-16

The following alternatives were rechecked against current provider documentation. They do not remove the global-live-feed blocker, but clarify what can be used for testing or enrichment.

### AISStream

- The provider's current website says new account sign-ups and API-key creation are disabled.
- The official GitHub README says the service is being deprecated on 31 December 2026.
- Do not build a new production dependency on AISStream. An already-existing key may continue to work temporarily, but availability and continuity are not guaranteed.
- References: https://www.aisstream.io/ and https://github.com/aisstream/aisstream

### Open AIS (open-ais.com) — separate from Open Waters

- This is a separate network and license, not the same service as Open Waters.
- Its current data license allows worldwide, royalty-free use in genuinely value-added/derived products, including risk assessment and analytics. A map or vessel-position feature can support such a product, but a standalone raw-position/tracking service is restricted.
- Restricted raw-feed or tracking redistribution requires both prior written permission from Open AIS and explicit opt-in from every affected data provider.
- Service access requires an ongoing contribution of quality AIS data from at least one qualifying receiver station on the account. Without independently available receiver hardware and a qualifying station, this is not presently an acquisition path for DarkFleet.
- The feed is provided without completeness, accuracy or uptime guarantees; preserve source and freshness metadata.
- References: https://open-ais.com/ and https://open-ais.com/license/data/

### Pelyr

- The published free plan is non-commercial and currently lists 50 vessel lookups by MMSI, a 3.5-million-km² stream area, up to 10 bounding boxes, three days of track history, and two API requests per minute.
- This may be useful for a small, explicitly non-commercial regional experiment or selected-vessel enrichment. It is not a worldwide continuous collector and is not a substitute for a global feed.
- Do not use in a commercial/public deployment unless the provider's terms expressly permit the intended use.
- Reference: https://dashboard.pelyr.com/pricing/

### VesselAPI

- The published free tier is 150 API calls per month, without a payment card. Positions are sourced from terrestrial AIS and coverage is strongest around coasts and ports, weaker offshore.
- The provider says the free tier covers use inside the user's own systems; displaying data to product users requires contacting the provider first.
- This is suitable only for carefully budgeted internal lookups or a bounded prototype after confirming the account terms. It cannot power continuous worldwide tracking.
- References: https://vesselapi.com/ and https://vesselapi.com/pricing

### Wingo Marine

- New accounts receive 200 one-time free API credits; ongoing usage requires paid credits or a plan.
- This is a trial allowance, not a recurring free tier. It must not be used as a zero-cost production dependency.
- Reference: https://wingo-marine.com/docs/api

### AISHub

- Access to the combined feed is conditional on contributing data from the user's own AIS receiver; the provider asks users to submit a station and reviews it.
- Without receiver hardware and a qualifying station, this is not a no-hardware acquisition route.
- Reference: https://www.aishub.net/

## Updated decision

1. Keep Open Waters as the validated bounded regional collector for allowed personal/non-commercial testing, with strict area and rate limits and source-level provenance.
2. Do not treat AISStream as a future dependency because new sign-ups are closed and the service is scheduled for deprecation.
3. Do not treat small free API quotas as a worldwide feed. Pelyr and VesselAPI can only support bounded experiments or selected lookups under their stated terms.
4. Open AIS and AISHub become realistic only if the project can contribute a qualifying receiver feed; no hardware purchase is authorized under the ₹0 budget.
5. Continue building the ingestion interface so a future licensed provider can be added without rewriting identity, sanctions, alert or dossier logic. Until then, global coverage remains explicitly unavailable rather than simulated.
