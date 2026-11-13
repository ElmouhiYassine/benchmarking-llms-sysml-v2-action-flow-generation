"""Greedy SysML generation with the base Qwen3.5-4B (--adapter none) or a LoRA adapter.

Run with the finetuning venv. Raw outputs are stored untouched (no post-repair).
Resumable: workflow ids already present in the output file are skipped.
"""
from __future__ import annotations

import argparse
import json
import time

import pandas as pd

from common import load_config, resolve, read_jsonl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--adapter", default="none", help="'none' for the base model, or an adapter directory")
    ap.add_argument("--tag", default=None, help="output tag; default 'base' or 'finetuned'")
    ap.add_argument("--limit", type=int, default=None, help="first N benchmark workflows (overrides config)")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    from mlx_lm import load, stream_generate
    from mlx_lm.sample_utils import make_sampler

    base = args.adapter.lower() == "none"
    tag = args.tag or ("base" if base else "finetuned")
    out_path = resolve(args.output) if args.output else resolve(cfg["results_dir"]) / f"generations_{tag}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    bench, gen = cfg["benchmark"], cfg["generation"]
    df = pd.read_csv(resolve(bench["csv"]))
    limit = args.limit if args.limit is not None else bench.get("limit")
    if limit:
        df = df.head(int(limit))
    done = {r["workflow_id"] for r in read_jsonl(out_path)} if out_path.exists() else set()
    todo = df[~df[bench["id_field"]].isin(done)]
    print(f"{tag}: {len(done)} done, {len(todo)} to generate -> {out_path}")
    if todo.empty:
        return

    adapter_path = None if base else str(resolve(args.adapter))
    model, tokenizer = load(cfg["model"]["id"], adapter_path=adapter_path)
    sampler = make_sampler(temp=gen["temperature"], top_p=gen["top_p"])

    def build_prompt(description: str) -> str:
        messages = [{"role": "system", "content": cfg["system_prompt"]},
                    {"role": "user", "content": description}]
        return tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=False, enable_thinking=gen["enable_thinking"])

    def generate(description: str) -> dict:
        text, last = "", None
        start = time.perf_counter()
        for resp in stream_generate(model, tokenizer, build_prompt(description),
                                    max_tokens=gen["max_tokens"], sampler=sampler):
            text += resp.text
            last = resp
        return {"text": text, "seconds": time.perf_counter() - start,
                "prompt_tokens": last.prompt_tokens, "generation_tokens": last.generation_tokens,
                "finish_reason": last.finish_reason}

    generate("Warm-up: receive a request and reply.")  # kernel compilation, excluded from timing

    with out_path.open("a", encoding="utf-8") as f:
        for i, row in enumerate(todo.itertuples(index=False), 1):
            wid, desc = str(getattr(row, bench["id_field"])), str(getattr(row, bench["input_field"]))
            res = generate(desc)
            rec = {
                "workflow_id": wid, "input": desc, "raw_output": res["text"],
                "generation_seconds": round(res["seconds"], 3),
                "prompt_tokens": res["prompt_tokens"], "generation_tokens": res["generation_tokens"],
                "finish_reason": res["finish_reason"], "tag": tag,
                "model": cfg["model"]["id"], "adapter": None if base else args.adapter,
                "decoding": {k: gen[k] for k in ("max_tokens", "temperature", "top_p", "enable_thinking")},
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"[{i}/{len(todo)}] {wid} {res['generation_tokens']} tok {res['seconds']:.1f}s {res['finish_reason']}")


if __name__ == "__main__":
    main()
