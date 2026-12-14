# Vessel identity resolution

The first resolver is intentionally conservative:

1. Two equal, valid IMO numbers (including check digit) are a strong identity match.
2. Two different valid IMO numbers are an identifier conflict and require review.
3. Equal MMSI values without two valid IMO numbers are only a possible match; MMSIs can change or be reassigned.
4. A normalized name match alone is a low-confidence review candidate.
5. No fuzzy name score is allowed to silently merge records.

The resolver returns a machine-readable result, basis, confidence label, review requirement and supporting identifier evidence. It does not infer sanctions status or wrongdoing.

All tests use synthetic examples, not real vessel records.


## Source-backed history

`darkfleet.identity_history.build_vessel_history()` groups observations only by valid IMO. Every accepted observation must include a source ID, source URL and timezone-aware observation timestamp. Reported changes to name, flag, owner, operator or manager retain both the previous and new source references. The code does not infer effective dates, silently merge on names, or treat a reported change as evidence of wrongdoing. Missing fields are not interpreted as removals. Tests use synthetic examples only.
