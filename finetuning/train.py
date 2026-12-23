"""LoRA or QLoRA training with TRL."""

import argparse
import json
import time
from dataclasses import asdict, dataclass

import torch
from datasets import Dataset
from peft import LoraConfig, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

from finetuning.data import SEED, load
from finetuning.model import ADAPTER, BASE_MODEL, load_tokenizer, messages


@dataclass(frozen=True)
class Training:
    epochs: float = 2
    batch_size: int = 1  # more can run out of memory on a 4 GB card
    accumulation: int = 8
    learning_rate: float = 2e-4
    rank: int = 16
    alpha: int = 32
    dropout: float = 0.05
    max_tokens: int = 384


def dataset(name: str) -> Dataset:
    # With separate prompt and completion, only the label counts towards the loss.
    return Dataset.from_list(
        [
            {
                "prompt": messages(row["text"]),
                "completion": [{"role": "assistant", "content": row["label"]}],
            }
            for row in load(name)
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qlora", action="store_true", help="load the base model in 4 bits")
    parser.add_argument("--resume", action="store_true", help="continue from the last checkpoint")
    parser.add_argument("--max-steps", type=int, default=-1, help="stop early, for a quick check")
    arguments = parser.parse_args()
    config = Training()
    quick = arguments.max_steps > 0  # must not replace the real adapter or its checkpoints
    adapter = ADAPTER.with_name("quick-check") if quick else ADAPTER

    # Leaves room for other programs, and makes PyTorch reuse its memory before asking for more.
    torch.cuda.set_per_process_memory_fraction(0.8)
    quantization = None
    if arguments.qlora:
        quantization = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float32,
        )
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, dtype=torch.float32, device_map={"": 0}, quantization_config=quantization
    )
    if arguments.qlora:
        model = prepare_model_for_kbit_training(model)
    trainer = SFTTrainer(
        model=model,
        processing_class=load_tokenizer(),
        train_dataset=dataset("train"),
        eval_dataset=dataset("validation"),
        peft_config=LoraConfig(
            r=config.rank,
            lora_alpha=config.alpha,
            lora_dropout=config.dropout,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
            task_type="CAUSAL_LM",
        ),
        args=SFTConfig(
            output_dir=str(adapter.with_name(f"{adapter.name}-checkpoints")),
            num_train_epochs=config.epochs,
            max_steps=arguments.max_steps,
            per_device_train_batch_size=config.batch_size,
            per_device_eval_batch_size=config.batch_size,
            gradient_accumulation_steps=config.accumulation,
            learning_rate=config.learning_rate,
            lr_scheduler_type="cosine",
            max_length=config.max_tokens,
            fp16=False,
            bf16=False,
            gradient_checkpointing=True,  # slower, but leaves room on a 4 GB card
            logging_steps=20,
            eval_strategy="epoch",
            save_strategy="epoch",
            save_total_limit=2,
            load_best_model_at_end=True,
            metric_for_best_model="eval_loss",
            seed=SEED,
            report_to="none",
        ),
    )
    started = time.perf_counter()
    trainer.train(resume_from_checkpoint=arguments.resume or None)
    trainer.save_model(str(adapter))
    summary = {
        "method": "QLoRA" if arguments.qlora else "LoRA",
        "seconds": round(time.perf_counter() - started),
        "steps": trainer.state.global_step,
        "gpu": torch.cuda.get_device_name(0),
        "peak_gpu_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2),
        "trainable_parameters": sum(
            p.numel() for p in trainer.model.parameters() if p.requires_grad
        ),
        "settings": asdict(config),
        "log": trainer.state.log_history,
    }
    (adapter / "training.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print({key: value for key, value in summary.items() if key != "log"})


if __name__ == "__main__":
    main()
