"""Combine the three enriched datasets into dataset/all_workflows.csv and draw a small random test set.

    python scripts/build_dataset.py [--test-size 10 --seed 42]

Only rows with a non-empty detailed_description and sysml_model are kept.
"""
import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ["sapsam", "sopbench", "worfbench"]
FIELDS = ["origin", "user_prompt", "sysml_model", "detailed_description"]
# Stratified test split so every source is exercised by the small test set.
DEFAULT_SPLIT = {"sapsam": 4, "sopbench": 3, "worfbench": 3}


def clean_header(name):
    return name.replace("\ufeff", "").strip('"')


def read_rows(path):
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = [clean_header(h) for h in next(reader)]
        for values in reader:
            yield dict(zip(header, values))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=str(ROOT / "dataset preparation" / "enrichment"))
    p.add_argument("--out", default=str(ROOT / "dataset"))
    p.add_argument("--test-size", type=int, default=10)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    out = Path(args.out)
    (out / "test").mkdir(parents=True, exist_ok=True)
    seen, per_source = set(), {}
    with open(out / "all_workflows.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for name in SOURCES:
            ids, skipped = [], 0
            for row in read_rows(Path(args.src) / f"{name}_nemotron_together.csv"):
                if not all((row.get(f) or "").strip() for f in ("origin", "sysml_model", "detailed_description")):
                    skipped += 1
                    continue
                if row["origin"] in seen:
                    raise SystemExit(f"Duplicate origin {row['origin']}")
                seen.add(row["origin"])
                writer.writerow({f: row.get(f, "") for f in FIELDS})
                ids.append(row["origin"])
            per_source[name] = ids
            print(f"{name}: kept {len(ids)}, skipped {skipped}")

    rng = random.Random(args.seed)
    if args.test_size == sum(DEFAULT_SPLIT.values()):
        split = DEFAULT_SPLIT
    else:
        base, extra = divmod(args.test_size, len(SOURCES))
        split = {n: base + (i < extra) for i, n in enumerate(SOURCES)}
    chosen = {i for n, k in split.items() for i in rng.sample(per_source[n], k)}
    with open(out / "all_workflows.csv", newline="", encoding="utf-8") as src, \
            open(out / "test" / f"test_{args.test_size}.csv", "w", newline="", encoding="utf-8") as dst:
        writer = csv.DictWriter(dst, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in csv.DictReader(src):
            if row["origin"] in chosen:
                writer.writerow(row)
    print("test ids:", sorted(chosen))


if __name__ == "__main__":
    main()
