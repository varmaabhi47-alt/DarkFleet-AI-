"""Command-line ingestion for official sanctions CSV publications."""
from __future__ import annotations

import argparse
import csv
import json
import io
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .normalize import normalize_csv_row


def ingest_csv(source_id: str, jurisdiction: str, url: str, output: Path) -> int:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "DarkFleet-AI/0.1 (open-source research; contact via GitHub)"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        text = response.read().decode("utf-8-sig" if charset.lower().replace("_", "-") == "utf-8" else charset, errors="replace")

    # utf-8-sig removes a possible BOM while keeping ordinary UTF-8 intact.
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")

    retrieved_at = datetime.now(timezone.utc).isoformat()
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("The downloaded CSV has no header row.")

    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with output.open("w", encoding="utf-8", newline="") as handle:
        for row in reader:
            record = normalize_csv_row(
                row,
                source_id=source_id,
                jurisdiction=jurisdiction,
                source_url=url,
                retrieved_at=retrieved_at,
            )
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest an official sanctions CSV into provenance-preserving JSONL.")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest-csv", help="Download and normalize an official CSV source")
    ingest.add_argument("--source-id", required=True)
    ingest.add_argument("--jurisdiction", required=True)
    ingest.add_argument("--url", required=True)
    ingest.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        count = ingest_csv(args.source_id, args.jurisdiction, args.url, args.output)
    except Exception as exc:  # surface failure; never fabricate fallback records
        print(f"ERROR: ingestion failed: {exc}", file=sys.stderr)
        return 1
    print(f"Ingested {count} source rows into {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
