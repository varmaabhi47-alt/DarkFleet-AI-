"""Lightweight sanctions-feed ingestion entry point for scheduled collection.

This module deliberately avoids importing the full research CLI (SAR, Torch,
training and inference modules) so independent feed workers stay small.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .normalize import normalize_csv_row, normalize_uk_row
from .ofac_xml import iter_ofac_sdn_xml
from .un_xml import iter_un_consolidated_xml
from .eu_xml import iter_eu_financial_sanctions_xml

USER_AGENT = "DarkFleet-AI/0.1 (open-source maritime compliance research)"

def _open(url: str, timeout: int):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)

def _write_csv(url: str, output: Path, *, uk: bool = False) -> int:
    with _open(url, 45) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        raw = response.read().decode("utf-8-sig" if charset.lower().replace("_", "-") == "utf-8" else charset)
    if uk:
        lines = raw.splitlines()
        first = next((i for i, line in enumerate(lines) if line.strip()), None)
        if first is not None and lines[first].lstrip("\ufeff").strip().lower().startswith("report date"):
            raw = "\n".join(lines[first + 1:])
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames or len(reader.fieldnames) < 2:
        raise ValueError("CSV header appears missing or malformed; refusing to ingest.")
    reader.fieldnames = [str(n).lstrip("\ufeff").strip() if n is not None else n for n in reader.fieldnames]
    if uk:
        headers = {str(n).strip().lower() for n in reader.fieldnames if n}
        if "unique id" not in headers or not ({"individual, entity, ship", "type of entity"} & headers):
            raise ValueError("UK Sanctions List CSV schema mismatch; required Unique ID and Type of entity (or legacy Individual, Entity, Ship).")
    output.parent.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc).isoformat()
    count = 0
    with output.open("w", encoding="utf-8", newline="") as handle:
        for row in reader:
            if not row or not any(v and v.strip() for v in row.values() if isinstance(v, str)):
                continue
            record = (normalize_uk_row(row, source_url=url, retrieved_at=retrieved) if uk else
                      normalize_csv_row(row, source_id="ofac", jurisdiction="US", source_url=url, retrieved_at=retrieved))
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    if count == 0:
        raise ValueError("No sanctions records found; refusing empty success.")
    return count

def _write_xml(url: str, output: Path, kind: str) -> int:
    parser = {"ofac": iter_ofac_sdn_xml, "un": iter_un_consolidated_xml, "eu": iter_eu_financial_sanctions_xml}[kind]
    timeout = 90 if kind in {"ofac", "un"} else 120
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    retrieved = datetime.now(timezone.utc).isoformat()
    with _open(url, timeout) as response, output.open("w", encoding="utf-8", newline="") as handle:
        for record in parser(response, source_url=url, retrieved_at=retrieved):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    if count == 0:
        raise ValueError(f"No {kind.upper()} sanctions entries found; refusing empty success.")
    return count

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lightweight official sanctions feed ingestion.")
    sub = parser.add_subparsers(dest="command", required=True)
    specs = {
        "ingest-uk-csv": ("https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv", "uk_sanctions_list.jsonl"),
        "ingest-ofac-xml": ("https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML", "ofac_sdn.jsonl"),
        "ingest-un-xml": ("https://scsanctions.un.org/resources/xml/en/consolidated.xml", "un_sc_consolidated.jsonl"),
        "ingest-eu-xml": ("https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw", "eu_financial_sanctions.jsonl"),
    }
    for name, (url, filename) in specs.items():
        p = sub.add_parser(name)
        p.add_argument("--url", default=url)
        p.add_argument("--output", type=Path, default=Path("data/processed") / filename)
    args = parser.parse_args(argv)
    try:
        if args.command == "ingest-uk-csv":
            count = _write_csv(args.url, args.output, uk=True)
        elif args.command == "ingest-ofac-xml":
            count = _write_xml(args.url, args.output, "ofac")
        elif args.command == "ingest-un-xml":
            count = _write_xml(args.url, args.output, "un")
        else:
            count = _write_xml(args.url, args.output, "eu")
        print(f"Ingested {count} {args.command} records into {args.output}", flush=True)
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
