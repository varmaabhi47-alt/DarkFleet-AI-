# Automated vessel intelligence pipeline

## Event triggers and cadence

The deterministic engine is in `src/darkfleet/event_intelligence.py`; the runner is
`scripts/build_vessel_dossiers.py`.

- **Vessel observed:** the bounded Open Waters workflow screens every accepted AIS
  position against the four official sanctions snapshots retrieved during that run.
  It writes one screening result per position and builds dossiers for vessels with
  a valid IMO or nine-digit MMSI.
- **Observed-vessel registry:** every accepted AIS observation updates a persistent, identifier-only registry (IMO/MMSI, reported name/call sign, first/last observed timestamps and source provenance). Raw positions remain only on the ephemeral runner; they are neither committed nor uploaded as workflow artifacts. Only a non-position collection summary is retained.
- **Designation changed:** a lightweight sanctions-only workflow polls the four official lists every six hours and re-screens the persistent vessel registry when it detects additions, amendments or removals. It publishes sanctions-refresh dossiers separately so it does not overwrite the fuller daily event dossiers. The daily pipeline also compares fresh official
  sanctions snapshots with the previous source snapshot. Added, amended and removed
  authority-record changes are recorded; fetch/ingestion timestamps are excluded from
  change fingerprints so routine refreshes do not appear as mass designation amendments.
  Only sources retrieved within 36 hours are compared; missing
  or stale sources are carried forward and are never treated as mass removals.
  All previously observed vessel identifiers are re-screened against the updated snapshot, and dossiers are rebuilt. If a feed is stale or unavailable, its previous snapshot is carried forward and is not interpreted as a removal or a clean result.
- **GFW maritime events:** AIS gaps, encounters, loitering and dark-rendezvous records
  are retained with provider IDs, timestamps, payloads and source links.
- **Satellite candidates:** only supplied detector candidate outputs are included.
  Unassigned candidates remain unassigned. Sentinel-1 catalogue metadata or an AIS
  footprint/time overlap is not itself a vessel detection.

## Identity and sanctions distinctions

Direct vessel-designation matching uses the existing vessel-only matcher and source
subject types. Exact valid IMO/MMSI identifiers are strong candidates; invalid IMO
checksums and fuzzy names remain review candidates.

Reported owner, operator, manager and combined owner/operator fields are separately
screened against person/entity sanctions records using exact normalized names. These
are **associated-party candidates**, never direct vessel designations. Name-only
companies remain unmerged graph candidates. Stable company identifiers are required
before company nodes can be merged. No beneficial owner or corporate control is
inferred from a name.

UK Sanctions List current and previous owner/operator fields are preserved as
combined-role relationships because the source does not always distinguish the
legal role. GFW registry extraction accepts only explicitly labelled owner/operator
fields and retains source/retrieval provenance. GFW identity API permission failures
remain visible; no missing ownership is fabricated.

## Explainable alerts and dossiers

Each published dossier summary includes identity basis, direct vessel sanctions
candidates, associated-party candidates, identity-history summary, relationship graph,
source-linked event and satellite summaries, and explainable alerts. Raw event payloads,
full position tracks and complete sanctions records are not embedded in public dossiers.

AIS gaps, encounters, loitering, dark-rendezvous events, SAR/CFAR candidates and
multi-signal correlations are separate explainable indicators. A multi-signal alert
lists the component signals and source evidence; it is not a probability or legal
conclusion. A SAR candidate without an explicit reliable vessel identifier is
preserved as an unassigned alert rather than attached to the nearest vessel.

## Output files

- `site/data/dossiers/IMO_<number>.json` or `MMSI_<number>.json` — compact source-linked dossier summaries
- `site/data/intelligence_alerts.json` — compact alerts with evidence counts and source URLs
- `site/data/sanctions_changes.json` — counts and a bounded sample of designation changes
- `site/data/sanctions_changes.full.json.gz` — complete compact change archive for audit
- `.darkfleet_state/sanctions_snapshot.jsonl.gz` — compressed comparison state; not published to Pages

The bounded AIS workflow uploads only a non-position collection summary as a one-day artifact. Raw events, positions, dossiers and tracks are not uploaded; the repository is public, so workflow artifacts must be treated as public.
The scheduled workflow publishes compact dossiers and alert summaries through the
existing Pages deployment. Full GFW payloads and raw event/track data remain ephemeral
on the runner and are not uploaded as workflow artifacts.

## Operational limitations

This is automated on the current workflow triggers, not a continuous global
streaming service. The Open Waters test workflow is manually dispatched and runs a
maximum three-minute regional collection. The daily pipeline checks designation
changes once per scheduled run. There is no provider push webhook for sanctions
changes and no always-on AIS subscriber in the strict zero-cost architecture.

The GFW Vessels API may deny ownership/identity endpoints for the configured token.
When that occurs, identity graph coverage is partial and the permission failure must
remain visible. GFW global presence is aggregate/historical context, not a live track.
A clean sanctions search is not legal clearance. Every candidate requires source
verification and human review.
