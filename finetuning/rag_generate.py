"""MLX-only phase of the isolated top-2 RAG experiment. Paths are CLI/cwd relative."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import time
from pathlib import Path

from common import read_jsonl, sha256_file


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def messages_for(system, query, examples):
    if len(examples) != 2 or len({e["origin"] for e in examples}) != 2:
        raise ValueError("Exactly two examples with distinct origins are required")
    messages = [{"role": "system", "content": system}]
    for example in examples:
        messages.extend([{"role": "user", "content": example["input"]},
                         {"role": "assistant", "content": example["target"]}])
    return messages + [{"role": "user", "content": query}]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--phase", choices=["plan", "smoke", "full"], required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    configuration = json.loads((directory / "configuration.json").read_text())
    cfg = configuration["experiment"]
    generation = cfg["generation"]
    from huggingface_hub import snapshot_download
    from mlx_lm.utils import load_config as model_config, load_tokenizer

    snapshot = Path(snapshot_download(cfg["model"]["id"], local_files_only=True))
    metadata = model_config(snapshot)
    tokenizer = load_tokenizer(snapshot, eos_token_ids=metadata.get("eos_token_id"))
    context_limit = metadata.get("max_position_embeddings") or metadata.get("text_config", {}).get(
        "max_position_embeddings")
    if not context_limit:
        raise ValueError("Cannot verify the model context window")
    tokenizer_hashes = {p.name: sha256_file(p) for p in snapshot.iterdir()
                        if p.name in {"tokenizer.json", "tokenizer_config.json", "chat_template.jinja",
                                      "config.json", "generation_config.json"}}
    provenance = {
        "model_id": cfg["model"]["id"], "revision": snapshot.name, "snapshot": str(snapshot),
        "tokenizer_files_sha256": tokenizer_hashes, "eos_token_ids": sorted(tokenizer.eos_token_ids),
        "context_limit": context_limit, "quantization": metadata.get("quantization"),
        "adapters_requested": None,
        "versions": {p: importlib.metadata.version(p) for p in
                     ["mlx", "mlx-lm", "transformers", "huggingface-hub"]},
    }
    provenance_path = directory / "model_provenance.json"
    if provenance_path.exists() and json.loads(provenance_path.read_text()) != provenance:
        raise ValueError("Model/tokenizer environment changed; use a new experiment directory")
    if not provenance_path.exists():
        save_json(provenance_path, provenance)

    def render(messages):
        return tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True,
            enable_thinking=generation["enable_thinking"])

    requests = read_jsonl(directory / "retrieval_requests.jsonl")
    plan_path = directory / "prompt_plan.jsonl"
    plans, logs = [], []
    for request in requests:
        messages = messages_for(cfg["system_prompt"], request["input"], request["examples"])
        prompt = render(messages)
        tokens = len(tokenizer.encode(prompt, add_special_tokens=True))
        if tokens + generation["max_tokens"] > context_limit:
            raise ValueError(f"{request['workflow_id']}: prompt + output exceeds context window")
        plan = {**request, "messages": messages, "prompt_tokens": tokens,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}
        plans.append(plan)
        logs.append({
            "workflow_id": request["workflow_id"], "query": request["input"],
            "examples": [{"id": e["id"], "origin": e["origin"], "similarity": e["similarity"],
                          "description_tokens": len(tokenizer.encode(e["input"])),
                          "sysml_tokens": len(tokenizer.encode(e["target"])),
                          "leakage_checks": e["leakage_checks"], "parser_valid": e["parser_valid"]}
                         for e in request["examples"]],
            "prompt_tokens": tokens, "prompt_sha256": plan["prompt_sha256"],
            "context_limit": context_limit, "output_budget": generation["max_tokens"],
            "truncated_input": False, "retrieval_seconds": request["retrieval_seconds"],
        })
    for path, rows in [(plan_path, plans), (directory / "retrieval_log.jsonl", logs)]:
        content = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        if path.exists() and path.read_text() != content:
            raise ValueError(f"Existing plan differs: {path}")
        if not path.exists():
            path.write_text(content, encoding="utf-8")
    print(f"Prompt plan: {len(plans)} workflows, exactly 2 examples each; "
          f"max input {max(p['prompt_tokens'] for p in plans)} tokens, context {context_limit}.",
          flush=True)
    if args.phase == "plan":
        return

    if args.phase == "smoke":
        ids = set(configuration["smoke_ids"])
        plans = [p for p in plans if p["workflow_id"] in ids]
        output_dir = directory / "smoke"
    else:
        gate = json.loads((directory / "smoke" / "smoke_gate.json").read_text())
        if not gate["passed"]:
            raise ValueError("Smoke test has not passed")
        output_dir = directory
    output_dir.mkdir(exist_ok=True)
    output_path = output_dir / "generations.jsonl"
    previous = read_jsonl(output_path) if output_path.exists() else []
    by_id = {p["workflow_id"]: p for p in plans}
    if len({r["workflow_id"] for r in previous}) != len(previous):
        raise ValueError("Duplicate workflow IDs in existing generation output")
    for record in previous:
        if record["workflow_id"] not in by_id:
            raise ValueError("Existing output contains an unexpected workflow")
        if (record["prompt_sha256"] != by_id[record["workflow_id"]]["prompt_sha256"]
                or record["decoding"] != generation or record["model_revision"] != snapshot.name
                or record["adapter"] is not None):
            raise ValueError("Incompatible generation resume")
    done = {r["workflow_id"] for r in previous}
    todo = [p for p in plans if p["workflow_id"] not in done]
    if not todo:
        print(f"{args.phase}: all {len(plans)} generations already saved.", flush=True)
        return

    import mlx.core as mx
    from mlx_lm import load, stream_generate
    from mlx_lm.sample_utils import make_sampler

    mx.random.seed(cfg["seed"])
    print(f"Loading base checkpoint {snapshot.name}; adapter_path=None.", flush=True)
    model, tokenizer = load(str(snapshot), adapter_path=None)
    adapter_layers = [name for name, module in model.named_modules()
                      if type(module).__name__.startswith(("LoRA", "DoRA"))]
    if adapter_layers:
        raise RuntimeError(f"Unexpected adapter layers: {adapter_layers}")
    save_json(output_dir / "loading_verification.json",
              {**provenance, "adapter_layer_count": len(adapter_layers)})
    sampler = make_sampler(temp=generation["temperature"], top_p=generation["top_p"])

    def generate(messages, progress=False):
        prompt = render(messages)
        start = time.perf_counter()
        pieces, last, last_update = [], None, start
        for response in stream_generate(model, tokenizer, prompt,
                                        max_tokens=generation["max_tokens"], sampler=sampler):
            pieces.append(response.text)
            last = response
            now = time.perf_counter()
            if progress and now - last_update >= 20:
                print(f"  generating: {response.generation_tokens} tokens, {now-start:.0f}s",
                      flush=True)
                last_update = now
        if last is None:
            raise RuntimeError("Generation stream returned no response")
        return "".join(pieces), last, time.perf_counter() - start

    print("Warm-up generation (excluded from timings).", flush=True)
    generate([{"role": "system", "content": cfg["system_prompt"]},
              {"role": "user", "content": "Warm-up: receive a request and reply."}], progress=True)
    with output_path.open("a", encoding="utf-8") as handle:
        for index, plan in enumerate(todo, len(done) + 1):
            print(f"[{args.phase} {index}/{len(plans)}] {plan['workflow_id']} starting",
                  flush=True)
            raw, response, seconds = generate(plan["messages"], progress=True)
            if response.prompt_tokens != plan["prompt_tokens"]:
                raise RuntimeError("Generation prompt length differs from verified plan")
            record = {
                "workflow_id": plan["workflow_id"], "input": plan["input"], "raw_output": raw,
                "generation_seconds": round(seconds, 3), "prompt_tokens": response.prompt_tokens,
                "generation_tokens": response.generation_tokens, "finish_reason": response.finish_reason,
                "last_token_id": int(response.token), "model": cfg["model"]["id"],
                "model_revision": snapshot.name, "adapter": None, "decoding": generation,
                "prompt_sha256": plan["prompt_sha256"], "tag": "base_rag_k2",
                "retrieved_ids": [e["id"] for e in plan["examples"]],
                "retrieval_seconds": plan["retrieval_seconds"],
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            print(f"  saved: {response.generation_tokens} output tokens, {seconds:.1f}s, "
                  f"{response.finish_reason}", flush=True)


if __name__ == "__main__":
    main()
