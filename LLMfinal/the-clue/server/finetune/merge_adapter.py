"""4bit(QLoRA)로 학습한 LoRA 어댑터를 fp16 기반 모델에 병합해 저장합니다.

    python -m finetune.merge_adapter --adapter runs/clue-llama-3b/adapter --out runs/clue-llama-3b/merged
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
from peft import AutoPeftModelForCausalLM
from transformers import AutoTokenizer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    model = AutoPeftModelForCausalLM.from_pretrained(str(a.adapter), dtype=torch.float16, device_map="cpu")
    merged = model.merge_and_unload()
    merged.save_pretrained(a.out)
    AutoTokenizer.from_pretrained(str(a.adapter)).save_pretrained(a.out)
    print(f"병합 완료 → {a.out}")


if __name__ == "__main__":
    main()
