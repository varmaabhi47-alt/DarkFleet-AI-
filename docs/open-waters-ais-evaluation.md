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

A manual GitHub Actions workflow, `.github/workflows/open-waters-ais-test.yml`, is
provided for a bounded test after this branch is merged. It has no schedule, no secrets,
no paid services and does not commit raw vessel positions to the repository. The output
is retained as a short-lived Actions artifact for inspection.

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

The collector is code-complete for a bounded connection attempt, but it is **not yet
verified against a live provider session**. The manual workflow must be run and its
welcome limits, event counts, timestamps, station provenance, and error frames reviewed
before the source can be marked operational. GitHub Actions is not a persistent
WebSocket host and this workflow is not continuous vessel tracking.

## Next integration gates

1. Run the bounded test in one explicitly chosen area.
2. Confirm actual reception coverage, latency, source/station diversity and event volume.
3. Feed only validated normalized positions into the existing AIS processor and SQLite
   store; keep raw events and rejected records auditable.
4. Connect the result to sanctions and vessel-identity screening only after the feed
   passes the test. Direct vessel designations remain separate from owner/company matches.
5. Evaluate an always-on architecture only if it can remain within the strict zero-cost
   and applicable data-use terms. No current free-tier claim establishes unlimited
   worldwide, continuous coverage.
