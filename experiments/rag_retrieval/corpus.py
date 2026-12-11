"""Corpus loading, column discovery, and test-set leakage exclusion."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pandas as pd


ALIASES = {
    "id": ("id", "workflow_id", "origin", "example_id", "sample_id"),
    "description": ("description", "detailed_description", "input", "user_prompt", "prompt"),
    "sysml": ("sysml", "sysml_model", "target", "target_sysml", "code", "model"),
    "source": ("source", "dataset", "source_dataset"),
    "category": ("category", "task_category", "workflow_type"),
}
TARGET_ALIASES = ("sysml", "sysml_model", "target", "target_sysml", "code", "model",
                  "reference_sysml")


def _column(columns, aliases, explicit=None):
    if explicit:
        if explicit not in columns:
            raise ValueError(f"Configured column {explicit!r} is absent; columns={list(columns)}")
        return explicit
    by_normalized = {re.sub(r"[^a-z0-9]", "", str(c).lower()): c for c in columns}
    for alias in aliases:
        key = re.sub(r"[^a-z0-9]", "", alias.lower())
        if key in by_normalized:
            return by_normalized[key]
    return None


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_corpus(path, *, id_field=None, description_field=None, sysml_field=None):
    """Load arbitrary CSV schema while retaining every non-target metadata column."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"RAG corpus CSV not found: {path}")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if frame.empty:
        raise ValueError(f"RAG corpus has no records: {path}")
    id_col = _column(frame.columns, ALIASES["id"], id_field)
    description_col = _column(frame.columns, ALIASES["description"], description_field)
    sysml_col = _column(frame.columns, ALIASES["sysml"], sysml_field)
    if not all((id_col, description_col, sysml_col)):
        raise ValueError(
            "Could not identify corpus ID, NL-description, and SysML columns. "
            f"Detected id={id_col}, description={description_col}, sysml={sysml_col}; "
            f"actual columns={frame.columns.tolist()}. Supply explicit column options."
        )
    rows = []
    seen = set()
    for line, record in enumerate(frame.to_dict("records"), start=2):
        wid = str(record[id_col]).strip()
        description, sysml = str(record[description_col]).strip(), str(record[sysml_col]).strip()
        if not wid or not description or not sysml:
            raise ValueError(f"Empty ID/description/SysML in corpus row {line}")
        if wid in seen:
            raise ValueError(f"Duplicate corpus identifier {wid!r} at CSV row {line}")
        seen.add(wid)
        metadata = {str(k): v for k, v in record.items()
                    if k not in {id_col, description_col, sysml_col}}
        rows.append({"id": wid, "origin": metadata.get("origin") or wid,
                     "input": description, "target": sysml,
                     "metadata": metadata, "source": metadata.get("source") or metadata.get("dataset"),
                     "category": metadata.get("category")})
    return rows, {
        "path": str(path), "sha256": sha256_file(path), "record_count": len(rows),
        "columns": frame.columns.tolist(), "id_field": id_col,
        "description_field": description_col, "sysml_field": sysml_col,
        "metadata_fields": [c for c in frame.columns if c not in {id_col, description_col, sysml_col}],
    }


def exclude_test_leakage(corpus, test_rows, *, threshold=0.8, exact_only=False):
    """Exclude identity and exact text/code matches; optionally exclude lexical near-duplicates."""
    test_ids, test_texts, test_targets = set(), set(), set()
    for row in test_rows:
        wid = str(row["workflow_id"]).strip()
        test_ids.add(wid)
        if "::" in wid:
            test_ids.add(wid.rsplit("::", 1)[0])
        test_texts.add(normalize(row["description"]))
        test_targets.add(normalize(row["reference_sysml"]))

    queries = [r["description"] for r in test_rows]
    descriptions = [r["input"] for r in corpus]
    if not queries:
        raise ValueError("Leakage filtering requires non-empty test descriptions")
    if not exact_only:
        import numpy as np
        from sklearn.feature_extraction.text import TfidfVectorizer
        vectorizer = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
        vectors = vectorizer.fit_transform(descriptions + queries)
        similarities = (vectors[:len(corpus)] @ vectors[len(corpus):].T).toarray()
        max_scores = similarities.max(axis=1) if len(corpus) else np.array([])

    kept, excluded = [], []
    for index, row in enumerate(corpus):
        reasons = []
        if row["id"] in test_ids or row["origin"] in test_ids:
            reasons.append("test_id_or_source_identity")
        if normalize(row["input"]) in test_texts:
            reasons.append("exact_test_description")
        if normalize(row["target"]) in test_targets:
            reasons.append("exact_test_target")
        score = None if exact_only else float(max_scores[index])
        if score is not None and score >= threshold:
            reasons.append("tfidf_near_duplicate")
        audit = {"max_test_description_tfidf": score,
                 "threshold": None if exact_only else threshold, "reasons": reasons}
        (excluded if reasons else kept).append(({**row, "leakage": audit}, audit))
    return [r for r, _ in kept], [{"id": r["id"], **audit} for r, audit in excluded]
