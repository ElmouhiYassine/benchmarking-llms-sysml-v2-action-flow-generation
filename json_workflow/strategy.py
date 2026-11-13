"""Opt-in JSON prompts with unchanged retrieval and verbatim SysML RAG examples."""
from pathlib import Path

from experiment_runner.dataset import check_leakage
from experiment_runner.strategies import PromptBundle, RagStrategy, _example_record
from experiment_runner.util import sha256_file

from .prompt import build_system_prompt, build_user_prompt


class JSONStrategy:
    def __init__(self, strategy_name, test_rows, experiment_cfg=None):
        self.name = strategy_name
        self.rag = None
        if strategy_name == "rag":
            cfg = experiment_cfg or {}
            self.rag = RagStrategy(
                cfg.get("strategies", {}).get("rag", {}), test_rows,
                cfg.get("leakage_policy", "error"),
            )
        self.examples = []
        if strategy_name == "few_shot":
            from .examples import fixed_examples
            self.examples = fixed_examples()
            check_leakage(test_rows, [
                {"id": f"json_example_{i}", "input": ex["input"],
                 "target": ex["reference_sysml"]}
                for i, ex in enumerate(self.examples)
            ], "error", "JSON few-shot examples")

    def setup(self):
        if self.rag is not None:
            self.rag.setup()

    def snapshot(self):
        examples = self.examples
        example_format = "json"
        if self.rag is not None:
            examples = [{"input": "<<RETRIEVED_DESCRIPTION>>", "target": "<<RETRIEVED_SYSML>>"}]
            example_format = "sysml"
        snapshot = {
            "prompt": {
                "builder": "json_workflow.prompt",
                "system_prompt": build_system_prompt(),
                "user_template": build_user_prompt("<<WORKFLOW_DESCRIPTION>>", examples, example_format),
                "source_sha256": sha256_file(Path(__file__).with_name("prompt.py")),
            },
            "few_shot": {"selection": "fixed_json_examples", "examples": self.examples}
            if self.examples else None,
        }
        if self.rag is not None:
            snapshot["rag"] = self.rag.retrieval_config()
        return snapshot

    def build(self, row):
        if self.rag is not None:
            retrieved = self.rag.retrieve(row)
            return PromptBundle(
                build_system_prompt(), build_user_prompt(row["description"], retrieved, "sysml"),
                retrieved_examples=[_example_record(i, ex) for i, ex in enumerate(retrieved, 1)],
                retrieval_config=self.rag.retrieval_config(),
            )
        return PromptBundle(
            build_system_prompt(), build_user_prompt(row["description"], self.examples),
            few_shot_examples=self.examples or None,
        )
