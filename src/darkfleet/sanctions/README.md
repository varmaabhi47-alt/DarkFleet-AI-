# Sanctions ingestion module

This module downloads an official CSV publication and emits JSON Lines records.

Example:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-csv \
  --source-id ofac_sdn \
  --jurisdiction US \
  --url "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV" \
  --output data/processed/ofac_sdn.jsonl
```

The downloader fails visibly on network or parsing errors. It does not silently substitute sample data. Each output record retains the original row, source URL, jurisdiction, source identifier, and retrieval timestamp.

**Important:** the generic normalizer is a first-pass envelope, not a complete legal or entity-resolution parser. Review authority-specific subject-type fields and list semantics before using records in compliance decisions.