"""Create a dataset copy retaining only the origin ID for SAP-SAM rows."""

import argparse
import csv
import sys
from pathlib import Path


def redact(source: Path, destination: Path) -> tuple[int, int]:
    csv.field_size_limit(sys.maxsize)
    with source.open(newline="", encoding="utf-8-sig") as src:
        reader = csv.DictReader(src)
        if not reader.fieldnames or "origin" not in reader.fieldnames:
            raise ValueError(f"{source} must have an origin column")
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f"{source} has duplicate column names")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("x", newline="", encoding="utf-8") as dst:
            writer = csv.DictWriter(dst, fieldnames=reader.fieldnames)
            writer.writeheader()
            total = redacted = 0
            for row in reader:
                if None in row or not row.get("origin", "").strip():
                    raise ValueError(f"Invalid row {reader.line_num} in {source}")
                if row["origin"].split("::", 1)[0].casefold() == "sapsam":
                    row = {field: row["origin"] if field == "origin" else ""
                           for field in reader.fieldnames}
                    redacted += 1
                writer.writerow(row)
                total += 1
    return total, redacted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    total, redacted = redact(args.input, args.output)
    print(f"Rows: {total}; SAP-SAM rows redacted: {redacted}; output: {args.output}")


if __name__ == "__main__":
    main()
