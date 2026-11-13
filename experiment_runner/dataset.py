"""Dataset loading, fixed test-set manifests, and test-set leakage checks."""
from __future__ import annotations

import csv
import json
import random
import re
import sys
from pathlib import Path

from .util import ROOT, atomic_write_json, fingerprint, sha256_file, utc_now


class LeakageError(RuntimeError):
    pass


class ManifestError(RuntimeError):
    pass


def resolve_path(path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else ROOT / path


def _clean(value) -> str:
    return "" if value is None else str(value)


def _normalize(text) -> str:
    return re.sub(r"\s+", " ", _clean(text)).strip()


def _read_records(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, list) else [data]


def load_dataset_rows(dataset_cfg: dict) -> list[dict]:
    """Load every row with complete dataset fields, in file order.

    Rows lacking an id, an input description, or a reference model are skipped,
    matching data.loaders.load_quality_instances which drops empty inputs.
    """
    path = resolve_path(dataset_cfg["path"])
    id_field = dataset_cfg.get("id_field", "origin")
    input_field = dataset_cfg.get("input_field", "detailed_description")
    original_field = dataset_cfg.get("original_description_field", "user_prompt")
    reference_field = dataset_cfg.get("reference_field", "sysml_model")
    category_field = dataset_cfg.get("category_field")
    category_part = dataset_cfg.get("category_origin_part")

    rows, seen = [], set()
    for record in _read_records(path):
        workflow_id = _clean(record.get(id_field))
        description = _clean(record.get(input_field))
        reference = _clean(record.get(reference_field))
        if not workflow_id or not description or not reference:
            continue
        if workflow_id in seen:
            raise ManifestError(f"Duplicate workflow id in dataset: {workflow_id}")
        seen.add(workflow_id)

        source = _clean(record.get(dataset_cfg.get("source_field") or "")) or None
        if source is None and isinstance(record.get("source"), dict):
            source = record["source"].get("dataset")
        if source is None and "::" in workflow_id:
            source = workflow_id.split("::")[0]

        category = _clean(record.get(category_field)) if category_field else None
        if not category and category_part is not None and "::" in workflow_id:
            parts = workflow_id.split("::")
            category = parts[category_part] if category_part < len(parts) else None

        rows.append(
            {
                "workflow_id": workflow_id,
                "dataset_source": source,
                "task_category": category or None,
                "description": description,
                "original_description": _clean(record.get(original_field)) or None,
                "reference_sysml": reference,
            }
        )
    return rows


def rows_fingerprint(rows: list[dict]) -> str:
    """Content fingerprint of the exact rows used, independent of unrelated dataset rows."""
    return fingerprint(
        [
            [r["workflow_id"], r["description"], r["original_description"], r["reference_sysml"]]
            for r in rows
        ]
    )


def create_manifest(name, dataset_cfg, rows, *, size=None, seed=None, manifests_dir) -> Path:
    path = resolve_path(manifests_dir) / f"{name}.json"
    if path.exists():
        raise ManifestError(f"Manifest {path} already exists; manifests are immutable. Choose a new name.")
    selected = list(rows)
    if size is not None:
        if size > len(rows):
            raise ManifestError(f"Requested {size} workflows but the dataset has only {len(rows)}")
        picked = set(random.Random(seed).sample(range(len(rows)), size))
        selected = [r for i, r in enumerate(rows) if i in picked]
    manifest = {
        "name": name,
        "created_at": utc_now(),
        "dataset_path": str(dataset_cfg["path"]),
        "dataset_file_sha256": sha256_file(resolve_path(dataset_cfg["path"])),
        "input_field": dataset_cfg.get("input_field", "detailed_description"),
        "selection": {"size": size, "seed": seed, "method": "file_order" if size is None else "random_sample"},
        "count": len(selected),
        "rows_fingerprint": rows_fingerprint(selected),
        "workflow_ids": [r["workflow_id"] for r in selected],
    }
    atomic_write_json(path, manifest)
    return path


def load_manifest(path) -> dict:
    path = resolve_path(path)
    if not path.exists():
        raise ManifestError(
            f"Test-set manifest not found: {path}. Create it first with "
            f"`python run_experiments.py --make-manifest NAME`."
        )
    with path.open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    if len(set(manifest["workflow_ids"])) != len(manifest["workflow_ids"]):
        raise ManifestError("Manifest contains duplicate workflow ids")
    return manifest


def select_manifest_rows(manifest: dict, rows: list[dict]) -> list[dict]:
    """Return dataset rows in manifest order; fail if the content changed since the manifest."""
    by_id = {r["workflow_id"]: r for r in rows}
    missing = [i for i in manifest["workflow_ids"] if i not in by_id]
    if missing:
        raise ManifestError(f"{len(missing)} manifest workflows missing from dataset, e.g. {missing[:3]}")
    selected = [by_id[i] for i in manifest["workflow_ids"]]
    if rows_fingerprint(selected) != manifest["rows_fingerprint"]:
        raise ManifestError(
            "Dataset content for the manifest workflows changed since the manifest was created "
            "(descriptions or reference models differ). Create a new manifest."
        )
    return selected


def check_leakage(test_rows: list[dict], pool: list[dict], policy: str, what: str):
    """Detect examples that coincide with a test workflow (by id/origin, description, or SysML).

    `pool` items use the retrieval-corpus shape: id, origin, input, target.
    policy "error" raises; "exclude" returns (kept, excluded_ids).
    """
    ids = {r["workflow_id"] for r in test_rows}
    texts = {_normalize(r["description"]) for r in test_rows}
    targets = {_normalize(r["reference_sysml"]) for r in test_rows}

    kept, leaked = [], []
    for item in pool:
        reasons = []
        if item.get("id") in ids or (item.get("origin") and item["origin"] in ids):
            reasons.append("id")
        if _normalize(item.get("input")) in texts:
            reasons.append("description")
        if _normalize(item.get("target")) in targets:
            reasons.append("reference_sysml")
        (leaked if reasons else kept).append((item, reasons))

    if leaked and policy == "error":
        sample = ", ".join(f"{i.get('id')}({'+'.join(r)})" for i, r in leaked[:5])
        raise LeakageError(
            f"{len(leaked)} {what} overlap the test set: {sample}. "
            f"Remove them or set leakage_policy to 'exclude' (retrieval corpus only)."
        )
    return [i for i, _ in kept], sorted(str(i.get("id")) for i, _ in leaked)
