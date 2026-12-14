# Sanctions ingestion module

The first source-specific adapter supports the official UK Sanctions List CSV and emits JSON Lines with provenance.

## UK Sanctions List

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-uk-csv
```

The command downloads the current UKSL CSV and writes `data/processed/uk_sanctions_list.jsonl`. The adapter uses the official `Individual, Entity, Ship` field and only extracts vessel-specific attributes for rows explicitly classified as `Ship`. It retains the complete source row, URL, retrieval timestamp, unique designation reference, regime and available IMO/flag/owner/operator details.

## Generic headered CSV utility

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-csv \
  --source-id example_source \
  --jurisdiction XX \
  --url "https://example.org/official-headered-list.csv" \
  --output data/processed/example.jsonl
```

**Do not use this generic command for OFAC legacy SDN.CSV.** OFAC's legacy CSV publication is a headerless relational data set split across SDN, ADD, ALT and SDN_COMMENTS files. A complete OFAC parser must join those files using their documented entity keys, or use OFAC's structured XML format. That adapter is not yet implemented.

The downloader fails visibly on network or parsing errors. It does not silently substitute sample data. This software is a research aid, not a legal screening determination.
