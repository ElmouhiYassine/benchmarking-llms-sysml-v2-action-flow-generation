import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer

from finetune.config import FineTuneConfig
from finetune.data import load_finetune_dataset
from finetune.formatters import add_text_field


def main() -> None:
    cfg = FineTuneConfig(
        model_name="Qwen/Qwen2.5-3B-Instruct",
        dataset_path="data/finetune_sample.csv",
        output_dir="outputs/sysml_lora",
        load_in_4bit=False,
    )

    dataset = load_finetune_dataset(
        path=cfg.dataset_path,
        input_col=cfg.input_col,
        target_col=cfg.target_col,
    )
    dataset = dataset.map(add_text_field)

    tokenizer = AutoTokenizer.from_pretrained(cfg.model_name, use_fast=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        cfg.model_name,
        torch_dtype=torch.bfloat16 if cfg.use_bf16 else torch.float16,
    )

    peft_config = LoraConfig(
        r=cfg.lora_r,
        lora_alpha=cfg.lora_alpha,
        lora_dropout=cfg.lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        # for plain LoRA, default attention-focused targeting is acceptable
    )

    training_args = SFTConfig(
        output_dir=cfg.output_dir,
        learning_rate=cfg.learning_rate,
        num_train_epochs=cfg.num_train_epochs,
        per_device_train_batch_size=cfg.per_device_train_batch_size,
        gradient_accumulation_steps=cfg.gradient_accumulation_steps,
        logging_steps=cfg.logging_steps,
        save_steps=cfg.save_steps,
        bf16=cfg.use_bf16,
        fp16=cfg.use_fp16,
        max_length=cfg.max_seq_length,
        report_to=[],
    )

    trainer = SFTTrainer(
        model=model,
        args=training_args,
        train_dataset=dataset,
        processing_class=tokenizer,
        peft_config=peft_config,
    )

    trainer.train()
    trainer.model.save_pretrained(cfg.output_dir)
    tokenizer.save_pretrained(cfg.output_dir)


if __name__ == "__main__":
    main()