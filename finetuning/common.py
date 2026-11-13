"""Shared helpers. The project root is added to sys.path only so existing utilities can be imported
(read-only); nothing outside finetuning/ is modified."""
from __future__ import annotations

import glob
import hashlib
import json
import sys
from pathlib import Path

FT_DIR = Path(__file__).resolve().parent
ROOT = FT_DIR.parent


def load_config(path=None) -> dict:
    import yaml

    with open(path or FT_DIR / "config.yaml", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def resolve(path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else (FT_DIR / path).resolve()


def use_project_modules():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_jsonl(path) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def expand(patterns) -> list[Path]:
    files = []
    for pattern in patterns:
        files.extend(Path(p) for p in sorted(glob.glob(str(resolve(pattern)))))
    return files


def chat_example(system_prompt, description, sysml) -> dict:
    return {"messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": description},
        {"role": "assistant", "content": sysml},
    ]}


def validate_chat_example(example, system_prompt) -> list[str]:
    """Problems with one JSONL entry (empty list = valid)."""
    problems = []
    if set(example) != {"messages"}:
        return [f"unexpected keys {sorted(example)}"]
    messages = example["messages"]
    if [m.get("role") for m in messages] != ["system", "user", "assistant"]:
        return ["roles must be system, user, assistant"]
    if any(not isinstance(m.get("content"), str) or not m["content"].strip() for m in messages):
        problems.append("empty or non-string content")
    if messages[0]["content"] != system_prompt:
        problems.append("system prompt differs from config")
    if "package " not in messages[2]["content"]:
        problems.append("assistant content has no SysML package")
    return problems
