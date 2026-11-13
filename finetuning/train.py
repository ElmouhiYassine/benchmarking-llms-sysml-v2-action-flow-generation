"""LoRA fine-tuning of Qwen3.5-4B with mlx-lm on Apple Silicon (finetuning virtual environment).

    python train.py                  # start training
    python train.py --resume         # continue from the latest saved checkpoint
    python train.py --dry-run        # print the resolved mlx-lm configuration only

Nothing starts automatically; this script is only run when you call it.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from common import load_config, read_jsonl, resolve

CHECKPOINT = re.compile(r"^(\d{7})_adapters\.safetensors$")


def latest_checkpoint(adapter_dir: Path):
    found = [(int(m.group(1)), p) for p in adapter_dir.glob("*_adapters.safetensors")
             if (m := CHECKPOINT.match(p.name))]
    return max(found, default=(0, None))


def build_mlx_config(cfg, adapter_dir, iters, val_batches, resume_file):
    t, data = cfg["training"], resolve(cfg["data"]["output_dir"])
    if t["fine_tune_type"] != "lora":
        sys.exit("only fine_tune_type: lora is configured; QLoRA is LoRA on the 4-bit model id used here")
    return {
        "model": cfg["model"]["id"],
        "train": True,
        "data": str(data),
        "fine_tune_type": "lora",
        "optimizer": t["optimizer"],
        "seed": cfg["seed"],
        "num_layers": t["num_layers"],
        "batch_size": t["batch_size"],
        "grad_accumulation_steps": t["grad_accumulation_steps"],
        "iters": iters,
        "val_batches": val_batches,
        "learning_rate": t["learning_rate"],
        "steps_per_report": t["steps_per_report"],
        "steps_per_eval": t["steps_per_eval"],
        "save_every": t["save_every"],
        "max_seq_length": t["max_seq_length"],
        "grad_checkpoint": t["grad_checkpoint"],
        "mask_prompt": t["mask_prompt"],
        "adapter_path": str(adapter_dir),
        "resume_adapter_file": str(resume_file) if resume_file else None,
        "lora_parameters": {"rank": t["lora_rank"], "scale": t["lora_alpha"] / t["lora_rank"],
                            "dropout": t["lora_dropout"]},
    }


def install_patches(cfg, metrics_path: Path, offset: int, started: float, session: int):
    """Small, local adjustments to mlx-lm; the installed package is not modified on disk."""
    import mlx.core as mx
    import mlx_lm.lora as lora
    import mlx_lm.tuner.datasets as datasets
    from mlx_lm.tuner.callbacks import TrainingCallback

    thinking = cfg["generation"]["enable_thinking"]

    def process(self, d):
        # Qwen3.5's template renders an (empty) <think> block for the assistant turn. mlx-lm's default
        # prompt offset ignores `enable_thinking`, which would leave part of that prefix in the loss.
        messages, tools = d[self.chat_key], d.get("tools", None)
        tokens = self.tokenizer.apply_chat_template(messages, tools=tools, return_dict=False)
        if not self.mask_prompt:
            return tokens, 0
        prompt = self.tokenizer.apply_chat_template(
            messages[:-1], tools=tools, add_generation_prompt=True, enable_thinking=thinking, return_dict=False)
        return tokens, len(prompt)

    datasets.ChatDataset.process = process

    class JsonlCallback(TrainingCallback):
        def _write(self, kind, info):
            record = {"kind": kind, **{k: v for k, v in info.items()},
                      "iteration": offset + int(info["iteration"]), "session": session,
                      "elapsed_s": round(time.time() - started, 1)}
            with open(metrics_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")

        def on_train_loss_report(self, info):
            self._write("train", info)

        def on_val_loss_report(self, info):
            self._write("val", info)

    lora.get_reporting_callbacks = lambda *a, **k: JsonlCallback()

    original_save = mx.save_safetensors

    def save_with_global_iteration(path, *args, **kwargs):
        match = CHECKPOINT.match(Path(path).name)
        if match and offset:
            path = str(Path(path).with_name(f"{offset + int(match.group(1)):07d}_adapters.safetensors"))
        return original_save(path, *args, **kwargs)

    mx.save_safetensors = save_with_global_iteration


def write_summary(cfg, results: Path, adapter_dir: Path):
    metrics_path, sessions_path = results / "training_metrics.jsonl", results / "training_sessions.jsonl"
    rows = read_jsonl(metrics_path) if metrics_path.exists() else []
    sessions = read_jsonl(sessions_path) if sessions_path.exists() else []
    train = sorted((r for r in rows if r["kind"] == "train"), key=lambda r: r["iteration"])
    val = sorted((r for r in rows if r["kind"] == "val"), key=lambda r: r["iteration"])

    with open(results / "loss_curve.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["iteration", "split", "loss"])
        writer.writerows([[r["iteration"], "train", r["train_loss"]] for r in train])
        writer.writerows([[r["iteration"], "valid", r["val_loss"]] for r in val])
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.figure(figsize=(7, 4))
        plt.plot([r["iteration"] for r in train], [r["train_loss"] for r in train], label="train")
        plt.plot([r["iteration"] for r in val], [r["val_loss"] for r in val], marker="o", label="validation")
        plt.xlabel("iteration")
        plt.ylabel("loss")
        plt.legend()
        plt.tight_layout()
        plt.savefig(results / "loss_curve.png", dpi=150)
        plt.close()
    except ImportError:
        pass

    seconds = sum(s.get("duration_s", 0) for s in sessions if s["event"] == "end")
    best = min(val, key=lambda r: r["val_loss"], default=None)
    checkpoints = sorted(p.name for p in adapter_dir.glob("*_adapters.safetensors"))
    summary = {
        "model": cfg["model"]["id"], "adapter_dir": str(adapter_dir),
        "iterations_completed": max((r["iteration"] for r in train), default=0),
        "training_seconds": round(seconds, 1), "sessions": len([s for s in sessions if s["event"] == "start"]),
        "trained_tokens": sum(
            max(r["trained_tokens"] for r in train if r["session"] == n)
            for n in {r["session"] for r in train}),
        "first_val_loss": val[0]["val_loss"] if val else None, "last_val_loss": val[-1]["val_loss"] if val else None,
        "best_val_loss": best["val_loss"] if best else None, "best_val_iteration": best["iteration"] if best else None,
        "last_train_loss": train[-1]["train_loss"] if train else None,
        "peak_memory_gb": max((r["peak_memory"] for r in train), default=None),
        "checkpoints": checkpoints, "hyperparameters": cfg["training"],
    }
    (results / "training_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--config")
    parser.add_argument("--resume", action="store_true", help="continue from the newest numbered checkpoint")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--iters", type=int, help="override the computed total iteration count (smoke tests)")
    parser.add_argument("--val-batches", type=int, help="override validation batches per evaluation")
    parser.add_argument("--adapter-dir", help="override training.adapter_dir")
    parser.add_argument("--results-dir", help="override results_dir")
    args = parser.parse_args()
    cfg = load_config(args.config)
    t = cfg["training"]

    adapter_dir = resolve(args.adapter_dir or t["adapter_dir"])
    results = resolve(args.results_dir or cfg["results_dir"])
    train_n = len(read_jsonl(resolve(cfg["data"]["output_dir"]) / "train.jsonl"))
    iters_per_epoch = math.ceil(train_n / t["batch_size"])
    total_iters = args.iters or iters_per_epoch * t["epochs"]

    done, checkpoint = latest_checkpoint(adapter_dir) if args.resume else (0, None)
    if args.resume and checkpoint is None:
        sys.exit(f"--resume: no numbered checkpoint in {adapter_dir}")
    if not args.resume and list(adapter_dir.glob("*_adapters.safetensors")):
        sys.exit(f"{adapter_dir} already contains checkpoints; use --resume or choose another --adapter-dir")
    remaining = total_iters - done
    if remaining <= 0:
        print(f"Training already complete ({done}/{total_iters} iterations).")
        return

    mlx_cfg = build_mlx_config(cfg, adapter_dir, remaining, args.val_batches or t["val_batches"], checkpoint)
    results.mkdir(parents=True, exist_ok=True)
    config_path = results / "mlx_lora_config.yaml"
    config_path.write_text(yaml.safe_dump(mlx_cfg, sort_keys=False), encoding="utf-8")
    print(f"{train_n} training examples, batch {t['batch_size']}: {iters_per_epoch} iterations/epoch, "
          f"{total_iters} total ({t['epochs']} epochs); starting at {done}, running {remaining}.")
    if args.dry_run:
        print(yaml.safe_dump(mlx_cfg, sort_keys=False))
        return

    adapter_dir.mkdir(parents=True, exist_ok=True)
    sessions = results / "training_sessions.jsonl"

    def log_session(**record):
        with open(sessions, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                     **record}) + "\n")

    started = time.time()
    previous = read_jsonl(sessions) if sessions.exists() else []
    install_patches(cfg, results / "training_metrics.jsonl", done, started,
                    session=sum(1 for s in previous if s["event"] == "start") + 1)
    import mlx_lm.lora as lora

    log_session(event="start", offset=done, iters=remaining, resumed_from=str(checkpoint) if checkpoint else None)
    sys.argv = ["mlx_lm.lora", "--config", str(config_path), "--train"]
    try:
        lora.main()
    finally:
        log_session(event="end", duration_s=round(time.time() - started, 1))
        summary = write_summary(cfg, results, adapter_dir)
        print(json.dumps({k: summary[k] for k in ("iterations_completed", "training_seconds", "last_val_loss",
                                                  "best_val_loss", "peak_memory_gb")}, indent=2))


if __name__ == "__main__":
    main()
