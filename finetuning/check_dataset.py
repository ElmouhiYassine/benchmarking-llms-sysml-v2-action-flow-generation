"""Integrity check of data/train.jsonl and data/valid.jsonl plus token-length report.

Run in the finetuning virtual environment (needs the model tokenizer):
    python check_dataset.py
Exit code 1 on any failure. Writes results/dataset_check.json.
"""
import json
import statistics
import sys

from common import FT_DIR, chat_example, load_config, read_jsonl, resolve, sha256_file, validate_chat_example


def main():
    cfg = load_config()
    data_dir = resolve(cfg["data"]["output_dir"])
    manifest = json.loads((data_dir / "selection_manifest.json").read_text(encoding="utf-8"))
    system_prompt = cfg["system_prompt"].strip()
    max_len = cfg["training"]["max_seq_length"]
    errors = []

    splits = {name: read_jsonl(data_dir / f"{name}.jsonl") for name in ("train", "valid")}
    for name, expected in (("train", cfg["data"]["train_size"]), ("valid", cfg["data"]["valid_size"])):
        if len(splits[name]) != expected:
            errors.append(f"{name}: {len(splits[name])} examples, expected {expected}")
        for i, example in enumerate(splits[name]):
            errors += [f"{name}[{i}]: {p}" for p in validate_chat_example(example, system_prompt)]
    for fname, digest in manifest["files_sha256"].items():
        if sha256_file(data_dir / fname) != digest:
            errors.append(f"{fname} changed since selection_manifest.json was written")
    users = [e["messages"][1]["content"] for s in splits.values() for e in s]
    targets = [e["messages"][2]["content"] for s in splits.values() for e in s]
    if len(set(users)) != len(users) or len(set(targets)) != len(targets):
        errors.append("duplicate descriptions or targets across the 400 examples")
    origins = [e["origin"] for s in manifest["examples"].values() for e in s]
    if len(set(origins)) != len(origins):
        errors.append("origin repeated in manifest")
    leak = manifest["leakage_checks"]
    for key in ("train_valid_origin_overlap", "train_valid_group_overlap", "benchmark_origin_overlap",
                "exact_duplicate_descriptions", "exact_duplicate_targets"):
        if leak[key]:
            errors.append(f"leakage check {key} = {leak[key]}")

    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(cfg["model"]["id"])
    report = {}
    for name, examples in splits.items():
        lengths, response, mismatched, truncated = [], [], [], []
        for i, example in enumerate(examples):
            messages = example["messages"]
            full = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=False)
            prompt = tokenizer.apply_chat_template(messages[:-1], tokenize=True, add_generation_prompt=True,
                                                   enable_thinking=cfg["generation"]["enable_thinking"],
                                                   return_dict=False)
            if full[:len(prompt)] != prompt:
                mismatched.append(i)
            lengths.append(len(full))
            response.append(len(full) - len(prompt))
            if len(full) > max_len:
                truncated.append(i)
        report[name] = {
            "examples": len(examples), "tokens_total": sum(lengths),
            "tokens_mean": round(statistics.mean(lengths), 1), "tokens_max": max(lengths),
            "tokens_p95": sorted(lengths)[int(0.95 * len(lengths)) - 1],
            "response_tokens_mean": round(statistics.mean(response), 1), "response_tokens_max": max(response),
            "truncated_at_max_seq_length": truncated, "prompt_prefix_mismatch": mismatched,
        }
        if truncated:
            errors.append(f"{name}: {len(truncated)} examples exceed max_seq_length={max_len}")
        if mismatched:
            errors.append(f"{name}: chat-template prompt prefix mismatch at {mismatched[:5]}")
    report.update(max_seq_length=max_len, leakage_checks=leak, errors=errors)
    out = resolve(cfg["results_dir"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "dataset_check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "leakage_checks"}, indent=2))
    print("DATASET OK" if not errors else f"DATASET CHECK FAILED ({len(errors)} problems)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
