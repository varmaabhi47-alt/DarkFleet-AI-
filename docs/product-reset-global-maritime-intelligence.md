# DarkFleet product reset: global maritime intelligence

## Product definition

DarkFleet continuously collects available vessel-position observations, screens vessel identities against authoritative sanctions designations, detects explainable anomalies, enriches high-priority vessels with ownership/registry/event/satellite evidence, and produces traceable investigation reports.

It is not primarily a manual IMO lookup tool, a SAR research laboratory, or a generic AI briefing dashboard.

## Truthful current baseline (repository snapshot reviewed 2026-12-15)

The committed `site/data/pipeline_status.json` reports:
- UK, OFAC SDN, UN and EU financial-sanctions source retrieval completed in the latest run. These feeds do not all directly designate ships; the parser must preserve subject type and legal scope.
- GFW collection returned 283,426 records, including 15,483 event records and 11,288 AIS-presence vessel rows.
- The configured AOIs are four regions only: Strait of Hormuz, Kerch Strait/Sea of Azov approach, Strait of Malacca and Eastern Mediterranean.
- The scheduled workflow runs daily and queries a seven-day interval for these AOIs.
- GFW vessel enrichment is partial: 20 candidate searches, 41 registry records and one insight record; two identity-history products are unavailable to this token.
- Earth Engine is disabled in the scheduled workflow.
- The report's 9,777 flagged vessel candidates are event-derived research candidates, not confirmed sanctioned vessels and not a count of all currently sailing ships.

Therefore the existing pipeline is not global continuous tracking. It must not be presented as such.

## Product principles

1. **Observation first.** Every position/event has source, source timestamp, retrieval timestamp, coordinates, and freshness. Never relabel an aggregate cell as a vessel position.
2. **Coverage honesty.** Display geographic coverage, source latency, vessel classes included, last successful collection and gaps. A missing position is not evidence of a vessel being absent.
3. **Identity discipline.** IMO/MMSI exact matches outrank multi-field candidates, which outrank name-only candidates. Ambiguous matches remain unresolved.
4. **Sanctions discipline.** Only explicit vessel/ship designations from the relevant authority are confirmed vessel designations. A sanctioned owner/company does not automatically make a ship sanctioned.
5. **Risk discipline.** AIS gaps, rendezvous, loitering, spoofing indicators and satellite detections are investigative leads, not proof of wrongdoing.
6. **Evidence-backed reporting.** Every factual assertion links to its source and observation time; unavailable fields remain unavailable.
7. **Free-first operation.** No paid infrastructure or API is silently introduced. Respect provider licenses and quotas.

## Target architecture

### A. Vessel observation collection
- Primary operational feed: a genuinely live or near-real-time AIS source with documented worldwide coverage and lawful use.
- Secondary source: GFW global AIS vessel-presence dataset for broad historical context; its documented availability is delayed by approximately 96 hours, so it cannot serve as the live feed.
- Store decoded position reports as immutable observations and maintain a latest-known-position view per resolved identity.
- Retain source-specific timestamps and do not merge contradictory identity claims silently.

### B. Identity and sanctions
- Normalize IMO, MMSI/SSVID, call sign, name, flag and vessel type.
- Refresh official sanctions sources and retain authority, designation type, legal instrument, source URL, retrieval time and raw source record.
- Resolve identity with explicit match tiers and human-review flags.
- Treat EU/UN person/entity records as entity screening unless an authority record explicitly designates a vessel.

### C. Automated watch and anomaly detection
- Screen each newly observed or materially changed vessel against current vessel designations.
- Re-evaluate tracked vessels when a sanctions feed changes.
- Detect explainable behaviour: long AIS gaps, identity changes, implausible jumps, rendezvous/loitering, unusual port-call patterns and proximity to defined areas.
- Use context and source coverage to avoid treating ordinary reception gaps as intentional disabling.

### D. Enrichment and satellite verification
- Retrieve GFW identity/registry/ownership/authorization data where permitted.
- Retrieve vessel histories and port/event context where provider access allows.
- Use SAR and optical satellite detections as independent observations with acquisition time, geometry, resolution, classification confidence and AIS-match status.
- Satellite detection is not continuous tracking and must not be described as a live position.

### E. Investigation dossiers
Each report includes identity, current/latest observed position, track timeline, sanctions findings, owner/operator/flag/registry history, event and anomaly evidence, satellite observations, source freshness, uncertainty, and source links.

## Delivery sequence

### Milestone 1 — honest operational foundation
- Simplify the dashboard to a global map, tracked-vessel list, alert queue, vessel dossier and source health.
- Make the current four-AOI GFW collection clearly labelled as regional, historical/near-real-time context.
- Separate confirmed sanctions, possible identity matches and behaviour alerts.
- Remove SAR Lab and optional AI-brief navigation from the operator-facing dashboard; preserve research code and reports under research/archive rather than deleting useful methods.

### Milestone 2 — global position ingestion
- Select and validate a legal, global, sufficiently fresh AIS feed.
- Implement a durable collector, deduplication, timestamp validation, latest-position index and bounded retention.
- Show a live map only after real global feed observations are being ingested and freshness is proven.
- If the only usable feed is delayed GFW presence, label it as delayed global context, not live tracking.

### Milestone 3 — full automatic screening
- Run sanctions screening on all newly observed vessel identities.
- Add designation-change re-screening and alert deduplication.
- Add ownership/registry enrichment for high-priority vessels.

### Milestone 4 — independent verification
- Integrate available GFW SAR and Sentinel-2 detections and Copernicus imagery metadata.
- Correlate by time and location with AIS observations; retain unmatched detections as satellite observations, not assumed vessel identities.
- Enable GEE/SAR processing only after a bounded real-scene test and provenance checks pass.

### Milestone 5 — autonomous reports
- Generate a report for each confirmed designation match and sufficiently supported high-priority anomaly.
- Include full evidence and confidence boundaries.
- Validate with real, manually reviewable cases before claiming operational readiness.

## Explicitly out of the core application

Preserve, but do not put in the operator workflow:
- OSSDD model-training experiments and checkpoint recovery.
- SAR benchmark suites, parameter sweeps and experimental CFAR/ML comparisons.
- Local SNAP research workflow and SAR Lab controls.
- Research-only model evaluation pages and optional generic AI briefs.

Do not delete the underlying research modules in this reset. They may later support validated satellite verification.

## Acceptance criteria for the first genuine product

DarkFleet is not called operational until all of these are demonstrated:
1. A documented worldwide vessel source is connected and its data is arriving at the advertised freshness.
2. The map shows actual source-backed vessel positions with observation timestamps.
3. Each newly observed vessel is normalized and screened against current official vessel designations.
4. A confirmed designation is distinguishable from a possible identity match and a behaviour alert.
5. Selecting a vessel opens a source-linked dossier with position history, identity, sanctions, registry/ownership and events where available.
6. A real case can be reproduced from stored source observations and raw evidence.
7. Source failure, stale data, missing coverage and API permission errors are visible rather than hidden.

## Live-feed source evaluation (checked 2026-12-15)

- **GFW global AIS presence:** available globally, but hourly vessel-presence data is delayed by approximately 96 hours and is distributed as gridded/aggregated presence. It is valuable for broad context and historical cross-checking, not a live vessel-position stream.
- **AISStream:** its official website describes a persistent real-time WebSocket feed and a global receiver network, but currently states that new account sign-ups and API-key creation are disabled. It is a candidate only if the user already has a valid key or the provider reopens access. Do not claim full worldwide completeness from the phrase "global network."
- **Open AIS:** contributor-gated access. Its current data license allows qualifying derived products, but use of its feed depends on contribution eligibility and service access; certain raw tracking/rebroadcast uses require both Open AIS written permission and each contributing provider's opt-in. DarkFleet must be treated as an independent analytical product, not a repackaged raw AIS service.
- **AIS Trail:** the configured candidate is documented as a limited historical free plan, not live global tracking.

No candidate has been connected or validated as DarkFleet's primary operational feed. Record exact coverage, latency, licensing and quota before selection.

## Human dependency that cannot be bypassed

A genuinely live global AIS feed may require provider approval, API credentials, written licensing permission, or a persistent runtime. Do not substitute mock positions or quietly use delayed/limited regional data. Continue all code, tests, dashboard simplification and free-source evaluation independently; request the user's action only when a real credential, provider approval, or account-side permission is strictly required.
