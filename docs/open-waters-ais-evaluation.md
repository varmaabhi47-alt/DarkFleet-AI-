# Open Waters AIS: bounded zero-cost evaluation

## What is implemented

DarkFleet has an opt-in Python WebSocket collector at `src/darkfleet/ais_open_waters.py`.
It uses the anonymous Open Waters endpoint and requires no token. Install it with:

```bash
python -m pip install -e ".[ais-live]"
PYTHONPATH=src python -m darkfleet.ais_open_waters \
  --bbox "minLat,minLon,maxLat,maxLon" \
  --duration-seconds 60
```

The bounding box must be supplied explicitly. Anonymous subscriptions are capped at
100 square degrees, 10 MMSIs, 20 messages/second per stream and two concurrent streams
per address. The collector only uses an area subscription and caps each run at 180 seconds
and 5,000 events. It does not create a permanent service or run continuously.

A GitHub Actions workflow, `.github/workflows/open-waters-ais-test.yml`, supports a
bounded manual test only. It has no schedule, no secrets and no paid services. Raw
provider events, normalized positions, dossiers and tracks remain on the ephemeral
runner and are neither committed nor uploaded. Only a non-position collection status
summary is retained as a one-day Actions artifact; the identifier registry and compressed
sanctions snapshot are persisted in the repository.

## Data-quality rules

- Only events whose `type` is `event`, whose `synthesized` field is exactly `false`,
  and whose `msg_type` is an AIS position-report type are promoted to normalized
  position observations.
- Static messages may carry cached coordinates. They are retained as raw events but
  never update the vessel's position timestamp.
- Every event retains its original provider payload, source, station, message ID,
  event time and local retrieval time.
- Position timestamps come from the provider's event time; retrieval time is stored
  separately. The existing AIS normalizer validates timezone-aware timestamps and
  computes measured latency.
- This is a bounded regional sample, not a worldwide feed. The provider's anonymous
  access is for non-commercial use only. Do not use this tier for commercial activity
  without a separately valid license or confirmed contributor eligibility.
- A reporting gap is not proof that a vessel intentionally disabled AIS. Receiver
  coverage, feed delays and equipment can all produce gaps.

## Operational status

The collector has passed one bounded live-provider test in the configured regional
area. Workflow run `49726739294` (60-second collection) received 1,460 normalized AIS
position observations across 10 MMSIs, ingested 86,176 sanctions records from the four
configured official feeds, screened 744 known vessel identifiers, and generated 693
dossiers. The run reported zero provider errors and successfully persisted the
compressed sanctions snapshot and identifier registry. Only the non-position collection status summary is retained in that Actions run; raw
positions and provider events are not published.

A later bounded run, `49732309900`, received 1,753 normalized AIS position observations,
read 86,176 sanctions records from all four configured feeds, re-screened 821 known
vessel identifiers and generated 821 dossiers. The collector and screening stages
completed with zero provider errors and zero alerts. Its state commit was rejected because
a concurrent main-branch update landed during the run; the data was not persisted. PR #53
adds shared workflow serialization and fetch/merge-before-push, but a fresh persistence
run is still required to verify that fix.

This verifies a short regional connection and downstream batch screening path only. It
does not establish global coverage, continuous tracking, representative reception,
independent source diversity, or production reliability. The 693 dossiers are the known
identifier registry screened, not vessels observed in that 60-second sample. Zero alerts
in this sample is not evidence that the vessels are safe. GitHub Actions is not a
persistent WebSocket host, and the workflow is not continuous vessel tracking.

## Next integration gates

1. Repeat bounded tests in explicitly chosen areas and at different times; quantify
   reception coverage, measured latency, station/source diversity and event volume.
2. Validate normalized observations against raw provider events and rejected records.
3. Evaluate whether the bounded data can be safely integrated into the existing AIS
   processor and SQLite store without treating a sample as continuous track history.
4. Keep sanctions and identity screening provenance explicit. Direct vessel designations
   remain separate from owner/company matches.
5. Evaluate any always-on architecture only if it remains within strict zero-cost and
   applicable data-use terms. No current free-tier claim establishes unlimited worldwide
   or continuous coverage.
