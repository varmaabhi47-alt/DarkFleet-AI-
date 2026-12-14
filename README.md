# DarkFleet AI

**Open-source maritime sanctions-risk and dark-vessel research platform.**

DarkFleet AI is a research and compliance-support project that combines official sanctions data with public maritime and satellite observations to surface explainable indicators for human review.

> **Important:** A risk flag is not a finding of wrongdoing. AIS gaps, unusual routes, identity changes, and satellite mismatches can have innocent explanations. DarkFleet AI does not make legal determinations or automatically accuse vessels.

## Project goals

- Screen official sanctions designations with jurisdiction and source provenance.
- Resolve vessel identity using IMO, MMSI, call sign, names, aliases, and flag history.
- Detect explainable AIS and vessel-behaviour anomalies.
- Compare public AIS observations with satellite imagery, including Sentinel-1 SAR where available.
- Preserve timestamps, source links, raw evidence, and confidence for every finding.
- Provide a research dashboard and auditable investigation reports.

## Current status

**Milestone 1 — sanctions data foundation (in progress).**

The first implementation provides a source registry and a standard-library ingestion pipeline for official CSV publications. Additional jurisdiction-specific adapters will be added only after their current formats and legal semantics are validated.

### Planned source coverage

| Jurisdiction / body | Source | Notes |
|---|---|---|
| United States | [OFAC Sanctions List Service](https://ofac.treasury.gov/sanctions-list-service) | SDN includes designated vessels; non-SDN lists are separate. |
| United Kingdom | [UK Sanctions List](https://www.gov.uk/government/publications/the-uk-sanctions-list) | Current UK source for designations, including specified ships. |
| European Union | [EU consolidated financial sanctions dataset](https://data.europa.eu/data/datasets/consolidated-list-of-persons-groups-and-entities-subject-to-eu-financial-sanctions) | Financial list; do not assume every record is a vessel designation. |
| United Nations | [UN Security Council Consolidated List](https://www.un.org/securitycouncil/content/un-sc-consolidated-list) | Primarily individuals and entities; match legal subject types carefully. |
| Other national regimes | Official government publications | Added incrementally after source and format verification. |

This table is a source roadmap, not a claim that every feed is already integrated.

## Quick start

Requires Python 3.10 or newer. No third-party packages are required for the initial ingestion module.

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

python -m darkfleet.sanctions.cli --help
```

Run from the repository root. To ingest a source, provide its official CSV URL and a source identifier:

```bash
python -m darkfleet.sanctions.cli ingest-csv \
  --source-id ofac_sdn \
  --jurisdiction US \
  --url "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV" \
  --output data/processed/ofac_sdn.jsonl
```

The first version preserves source columns and records provenance. It does not infer that every listed entity is a ship.

## Design principles

1. **Official sources first:** retain the source URL, retrieval time, and original fields.
2. **No fabricated observations:** synthetic data is used only in clearly labelled tests.
3. **Legal distinctions matter:** designation lists differ in scope and legal effect.
4. **Human review:** risk indicators are explainable and never treated as proof.
5. **Data latency is visible:** every observation must retain its acquisition or publication time.
6. **Privacy and safety:** the project focuses on commercial maritime compliance research, not tactical military tracking.

## Repository layout

```text
src/darkfleet/sanctions/   sanctions ingestion and normalization
config/sources.yaml        official source registry
tests/                     synthetic unit tests
data/processed/            local generated outputs (not committed)
```

## Limitations

- The initial module is not a complete global sanctions-screening service.
- CSV ingestion is format-agnostic; source-specific parsing and validation remain necessary.
- A name match alone is not sufficient to establish identity.
- Public AIS and satellite datasets have coverage, licensing, and latency limitations.
- This software is not legal advice and is not a substitute for official list checks or professional due diligence.

## License

MIT. See [LICENSE](LICENSE).
