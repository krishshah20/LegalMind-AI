# Fine-tuning experiment

Teaches a small open model to name the type of a contract clause, and checks whether that beats the original model and a simple classifier. The application does not use it.

It needs its own environment, because PyTorch is large, and an NVIDIA GPU with 4 GB.

```powershell
python -m venv finetuning\.venv
finetuning\.venv\Scripts\python -m pip install "torch==2.14.1+cu126" --extra-index-url https://download.pytorch.org/whl/cu126
finetuning\.venv\Scripts\python -m pip install -r finetuning\requirements.txt

finetuning\.venv\Scripts\python -m finetuning.data                  # prepare the clauses
finetuning\.venv\Scripts\python -m finetuning.train                 # LoRA. Add --qlora for 4-bit
finetuning\.venv\Scripts\python -m finetuning.evaluate              # compare, write docs/FINETUNING_REPORT.md
finetuning\.venv\Scripts\python -m finetuning.predict "This Agreement is governed by the laws of Delaware."
```

The result is in the [report](../docs/FINETUNING_REPORT.md). The full run used LoRA. `--qlora` has only been checked for 5 steps, where it needed 1.1 GB of GPU memory instead of 2.3 GB.

Training continues from the last checkpoint with `--resume`. `--max-steps 5` is a quick check that keeps its files apart from the real result. Results go to `finetuning/output/`, which is not in Git.
