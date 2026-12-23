"""The prompt, loading and batched prediction, shared by training, evaluation and inference."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from finetuning.data import LABELS

BASE_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
ADAPTER = Path("finetuning/output/adapter")


def messages(text: str) -> list[dict[str, str]]:
    """The same prompt for both models. It lists the labels, so the base model has a fair chance."""
    system = "Name the type of the contract clause. Reply with exactly one of: "
    return [
        {"role": "system", "content": system + ", ".join(LABELS.values()) + "."},
        {"role": "user", "content": text},
    ]


def load_tokenizer() -> Any:
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    tokenizer.padding_side = "left"  # needed to generate in batches
    return tokenizer


def load_model(adapter: Path | None = None) -> Any:
    # Full precision: half precision is unreliable on GTX 16 cards, and this model is small.
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, dtype=torch.float32, device_map={"": 0}
    )
    if adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, str(adapter))
    return model.eval()


@torch.inference_mode()
def predict(model: Any, tokenizer: Any, texts: Sequence[str], batch_size: int = 16) -> list[str]:
    replies = []
    for start in range(0, len(texts), batch_size):
        prompts = [
            tokenizer.apply_chat_template(messages(t), tokenize=False, add_generation_prompt=True)
            for t in texts[start : start + batch_size]
        ]
        inputs = tokenizer(prompts, return_tensors="pt", padding=True).to(model.device)
        output = model.generate(
            **inputs, max_new_tokens=12, do_sample=False, temperature=None, top_p=None, top_k=None
        )
        new = output[:, inputs["input_ids"].shape[1] :]
        replies += tokenizer.batch_decode(new, skip_special_tokens=True)
    return replies
