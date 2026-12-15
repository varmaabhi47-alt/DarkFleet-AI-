# Global Fishing Watch intelligence integration

DarkFleet consumes GFW API v3 as an evidence source. Collection is bounded by region, date window, pagination limits and a cap on vessel lookups. Provider responses are preserved with dataset IDs, source URLs and retrieval timestamps.

## Integrated products
- Events: encounters, loitering, AIS gaps, apparent fishing, port visits, longline-set events and dark-rendezvous event type. Extended event pagination is bounded to 10 pages of up to 1,000 records per event class; truncation is explicitly reported.
- Vessel identity search: AIS identity and registry search using IMO, MMSI, callsign or vessel name, requesting match criteria, ownership and authorizations.
- Vessel details: full registry information (registries-info-data=ALL) and potential related self-reported identity records for returned GFW vessel IDs.
- Vessel insights: fishing in no-take MPAs, fishing where known RFMO authorization is absent, AIS coverage, AIS-off events, flag changes, RFMO IUU list presence, MOU-list indicators and longline-set indicators. If GFW returns a 403 naming specific denied insight types, the collector removes only those named types and retries with the remaining requested types; the output records denied types and reports `partial_permissions` rather than hiding the limitation.
- 4Wings: SAR unmatched grid cells, Sentinel-2 unmatched grid cells, AIS vessel-presence grids, AIS apparent-fishing effort, and a separate region-aggregated AIS presence report grouped by VESSEL_ID (including available MMSI/IMO/name/flag/type identifiers). The vessel-level report is fetched sequentially because GFW documents one active 4Wings report per token.

## Runtime controls
- GFW_API_TOKEN is required for authenticated GFW API access.
- GFW_DAYS controls the regional lookback window (1-30 days).
- GFW_EVENTS_PAGE_SIZE and GFW_EVENTS_MAX_PAGES bound existing event pagination.
- GFW_MAX_VESSEL_LOOKUPS caps the number of identity search terms per daily run (clamped to 1-50; default 20).

## Output
- data/processed/gfw_region_*.json, gfw_events.jsonl and gfw_status.json retain the complete regional event and 4Wings responses in the runner workspace.
- site/data/gfw_vessel_intelligence.json contains the separate registry and insights payload consumed by the dashboard.
- site/data/latest_report.json contains up to 2,000 prioritized vessel events, up to 500 highest-detection SAR grid cells, up to 2,000 unresolved events, up to 5,000 highest-triage vessel candidates, at most 10 related-event summaries per vessel, and compact sanctions match evidence. All eligible events are screened before the dashboard arrays are bounded; full source evidence remains in the workflow artifact.
- The workflow uploads complete raw GFW regional payloads plus full screening candidates/sanctions evidence as the GitHub Actions artifact named darkfleet-gfw-research-<run_id> for 14 days.

## Interpretation and safety
GFW event classes are model-derived indicators and may be delayed. AIS gaps are not proof of intentional disabling. Apparent fishing is not a legal finding. Port-visit confidence is meaningful and should be retained when available. SAR and Sentinel-2 4Wings report outputs are spatial-temporal aggregates: cell-centre coordinates are not individual vessel positions. AIS vessel presence is gridded presence, not a continuous track.

The configured GFW token must have explicit Vessels API permission for registry search, ownership and Insights requests. A 403 response is recorded as permission_denied and repeated requests are stopped. The 4Wings AIS-presence report remains a fallback identity source when that permission is unavailable.

Vessel search and detail array parameters use indexed query keys (for example datasets[0] and includes[0]); the Insights API uses POST with a JSON body containing `vessels`, `includes`, `startDate` and `endDate`. The Events Stats request uses camelCase startDate/endDate fields and the plural encounters dataset ID.

Vessel search results remain candidate identities. DarkFleet does not silently merge search results into a vessel case based on fuzzy names. Registry ownership and authorization records can be incomplete or historical; source dates and jurisdiction must be checked. A GFW IUU/MOU insight is a provider-reported indicator, not a substitute for checking the current primary list.

The Interaction API requires tile z/x/y and cell indices. This pipeline does not invent those inputs from report grid centroids, so per-cell interaction requests remain a separate follow-on integration until tile/cell identifiers are obtained from the matching MVT tile flow.

GFW data use is subject to the provider's current terms and quotas. This project is configured for non-commercial research use; review terms before any other use.

## Regional activity baselines
The regional Events Stats API adds event totals, distinct vessel/flag counts and a time series for fishing, encounters, loitering, AIS-off and port-visit products. It is aggregate context for comparing regions and time windows, not a vessel-level signal.
