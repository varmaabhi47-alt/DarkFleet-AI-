# DarkFleet automated GFW + GEE research pipeline

## Data flow

The daily GitHub Actions job downloads official sanctions publications, queries Global Fishing Watch API v3 for unmatched Sentinel-1 SAR 4Wings grid aggregates and vessel encounter, loitering and AIS-gap events, optionally reviews event areas with Google Earth Engine Sentinel-1 GRD, resolves vessel identity against the downloaded sanctions JSONL records, calculates a transparent research-priority score, writes a static JSON report, and deploys `site/` to GitHub Pages.

The core Python package uses the standard library only. The Earth Engine client is an optional extra: `pip install -e '.[gee]'`. No SNAP, Java, SAFE archive download, rasterio, NumPy, or local machine is required by the daily workflow.

## GFW data semantics

- SAR source: `public-global-sar-presence:latest`, filtered with `matched='false'`.
- The documented 4Wings SAR report is spatially and temporally aggregated. It returns detection counts and grid-cell centre coordinates, not a per-vessel SAR detection record. The dashboard labels these as SAR grid cells and does not identify a ship from them.
- Events source datasets: `public-global-encounters-events:latest` and `public-global-loitering-events:latest`, and `public-global-gaps-events:latest` (GAP_START/GAP).
- API calls use a bearer token, bounded pagination and bounded exponential retry for HTTP 429. HTTP status, response reason and rate-limit headers are retained on failures. GFW 4Wings allows only one concurrent report per user, so the daily workflow runs region reports sequentially; a 524 timeout is surfaced rather than replaced with invented data.
- The four configured AOIs in `config/maritime_regions.json` are editable research regions, not risk determinations.

## GEE SAR review

GEE uses `COPERNICUS/S1_GRD`, already processed by Google to calibrated Sigma0 backscatter in decibels and terrain corrected. Google's documented GRD processing does not apply radiometric terrain flattening, so steep-terrain radiometry needs separate caution. The optional verifier queries VV and VH separately, filters to IW mode and the event's supplied date, masks land with the global MODIS MOD44W water mask, computes a local-contrast score (research threshold 3.0 standard-deviation-like units), and downloads up to ten small PNG review thumbnails (VV/VH prioritized per event) into `site/data/sar_chips/`.

The MOD44W mask is a historical 250 m global land/water mask whose archive ends in 2015. Coastal pixels, ports, new reclamation, islands and small features need human review. The local-contrast value and 3.0 threshold are exploratory heuristics, not a validated CFAR detector or ship classifier. GEE does not run DarkFleet's Faster R-CNN model, does not create a georeferenced Sentinel-1 GeoTIFF for that model, and does not replace a future scientific validation effort. GEE Community Tier is free for verified non-commercial use, but is quota-limited; 150 EECU-hours/month is not unlimited compute. Registration and annual reverification are required. Avoid enabling unrelated billable Google Cloud services.

## Secrets and repository variables

Before adding the token, confirm GFW eligibility: its current terms require an organization-backed application. Add these under **GitHub repository → Settings → Secrets and variables → Actions** only after GFW issues an authorized API token. For GEE, register a verified non-commercial project, enable the Earth Engine API, and authorize the service account for that project. Select Google's **Community Tier** for the zero-cost path: it currently includes 150 EECU-hours/month for verified non-commercial projects without additional requirements, and non-commercial Earth Engine access does not require a payment card. When quota is exhausted, projects enter restricted mode rather than incurring Earth Engine compute charges. Do not enable unrelated paid Google Cloud services or choose a tier requiring billing verification. Non-commercial status must be reverified annually. Follow Google's current onboarding and quota terms:

| Name | Type | Required | Purpose |
|---|---|---:|---|
| `GFW_API_TOKEN` | Secret | Yes for primary feed | Personal GFW API access token |
| `GEE_SERVICE_ACCOUNT_JSON` | Secret | Optional | Preferred: entire service-account JSON key, stored only in Actions |
| `GEE_SERVICE_ACCOUNT_KEY` | Secret | Optional alternative | Private-key PEM used with `GEE_SERVICE_ACCOUNT_EMAIL` |
| `GEE_PROJECT_ID` | Secret or variable | Optional | Google Cloud project registered for Earth Engine |
| `GEE_SERVICE_ACCOUNT_EMAIL` | Secret or variable | Optional | Used with `GEE_SERVICE_ACCOUNT_KEY`, or as fallback if the JSON omits `client_email` |
| `LLM_API_KEY` | Secret | Optional | API key for an OpenAI-compatible or Gemini REST endpoint |

Only the ten highest research-priority vessel candidates receive API-backed briefs by default (configurable with `LLM_MAX_BRIEFS`, capped at 50). With no API key, summaries use deterministic local templates. Use only an endpoint whose free-tier terms you have verified; a user-supplied third-party API key may have its own billing terms.\n\nOptional repository **Variables**:
- `LLM_API_URL`: OpenAI-compatible chat completions URL or Gemini `generateContent` URL. For a Gemini model URL, use `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`.
- `LLM_MODEL`: model name (required when the URL contains `{model}`).

Do not put tokens or private keys in source files, the dashboard, committed configuration, issue comments, workflow logs, or the `LLM_API_URL` query string. The Gemini adapter sends its key in an HTTP header. GFW tokens are personal to the authorized account and must never be shared or exposed in the public website. The pipeline never publishes credentials.

## Enable GitHub Pages and run

1. Open **Settings → Pages** in the repository.
2. Set **Build and deployment → Source** to **GitHub Actions**.
3. Add the desired repository secrets and variables above.
4. Open **Actions → DarkFleet Daily Maritime Intelligence → Run workflow** to run a manual test after the integration branch is merged into `main`.
5. The scheduled workflow runs daily at 06:30 UTC once this workflow is present on the default branch.

GitHub Actions schedules run from the default branch. A draft feature branch does not activate the daily schedule. The first deployment may require Pages to be enabled in repository settings.

## Output files

- `site/data/latest_report.json`: event evidence, vessel candidates, sanctions identity matches, GEE chips, source provenance and pipeline status.
- `site/data/pipeline_status.json`: per-source status, timestamps and errors.
- `site/data/ai_briefs.json`: evidence-constrained optional summaries or deterministic fallback summaries.
- `site/data/sar_chips/*.png`: small GEE review images, when GEE is configured and scenes are available.

Missing credentials are reported as explicit skipped states. A provider failure does not create synthetic vessel events or SAR detections. A no-data response remains an empty result with its source status and query metadata.

## Research triage score\n\nEach vessel-event candidate receives a transparent 0–100 research-priority score: exact IMO/MMSI sanctions identifier match +75; fuzzy identity candidate +50 multiplied by its matcher confidence; documented flag-history difference +10; GFW encounter +10, loitering +15, or AIS-gap +20. The score is capped at 100, its component signals are included in the JSON, and it is explicitly not a probability or legal determination. Match confidence is shown separately. These weights are triage heuristics, not empirically calibrated weights.\n\n## Legal, licensing and interpretation

GFW and Earth Engine integrations are intended for eligible non-commercial research use. Review current provider terms, API rate limits, Earth Engine eligibility and quotas before enabling them. Sentinel data remains subject to the applicable Copernicus Sentinel Data Terms. A free tier is not a promise of unlimited compute or availability.

Sanctions matches, GFW events, unmatched SAR grid cells and GEE bright/local-contrast targets are explainable research indicators for human review, not legal determinations or proof of wrongdoing. An unmatched SAR cell is not an identified vessel. An AIS-gap event is not proof of intentional disabling, and an AIS non-match is not proof that AIS was switched off. Verify every candidate against original authority records and contextual evidence.

## SNAP / local SAFE pipeline status

The existing `download-sentinel1`, SAFE extraction, SNAP graph, SNAP GPT execution and local CA-CFAR commands are retained as legacy/experimental research tooling. They are not called by the daily GitHub Actions workflow and are not required for GFW/GEE operation. Do not use them in the zero-local-compute production path. They can be revisited later for controlled, separately resourced scientific comparisons.
