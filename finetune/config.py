from dataclasses import dataclass
from pathlib import Path


@dataclass
class FineTuneConfig:
    model_name: str = "Qwen/Qwen2.5-3B-Instruct"
    dataset_path: str = "data/finetune_sample.csv"
    output_dir: str = "outputs/sysml_lora"

    input_col: str = "user_prompt"
    target_col: str = "sysmlcode"

    max_seq_length: int = 2048
    num_train_epochs: int = 1
    per_device_train_batch_size: int = 1
    gradient_accumulation_steps: int = 8
    learning_rate: float = 2e-4
    logging_steps: int = 10
    save_steps: int = 100
    eval_steps: int = 0

    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05

    use_bf16: bool = True
    use_fp16: bool = False

    load_in_4bit: bool = False
    bnb_4bit_quant_type: str = "nf4"
    bnb_4bit_use_double_quant: bool = True

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir)