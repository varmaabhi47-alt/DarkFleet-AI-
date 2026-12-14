# Sanctions ingestion module

The module currently includes source-specific adapters for the official UK Sanctions List CSV and OFAC SDN XML.

## UK Sanctions List

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-uk-csv
```

The command writes `data/processed/uk_sanctions_list.jsonl`. It uses the official `Individual, Entity, Ship` field and extracts vessel-specific attributes only for rows explicitly classified as `Ship`.

## OFAC SDN XML

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-ofac-xml
```

The command streams the official SDN XML and writes `data/processed/ofac_sdn.jsonl`. It preserves source subject types, aliases, program tags, identifier types and vessel attributes. An identifier is labelled IMO or MMSI only when OFAC's identifier type explicitly says so; generic vessel-registration identifiers are not guessed to be IMO numbers.

## Generic headered CSV utility

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-csv \
  --source-id example_source \
  --jurisdiction XX \
  --url "https://example.org/official-headered-list.csv" \
  --output data/processed/example.jsonl
```

**Do not use this generic command for OFAC legacy SDN.CSV.** OFAC's legacy CSV publication is a headerless relational data set split across SDN, ADD, ALT and SDN_COMMENTS files. A complete parser must join those files using their documented entity keys. DarkFleet uses the standard OFAC XML export instead.

The downloader fails visibly on network or parsing errors. It does not silently substitute sample data. This software is a research aid, not a legal screening determination.
