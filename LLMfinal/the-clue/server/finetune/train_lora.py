"""MuSR 데이터로 Llama 를 LoRA(QLoRA) 파인튜닝합니다.

GPU 1장(Colab 무료 T4 16GB 가능)에서 Llama 3.2 3B 는 약 30~40분, Llama 3.1 8B 는 4bit 로 1~2시간 걸립니다.

    pip install -r finetune/requirements.txt
    python -m finetune.train_lora --base unsloth/Llama-3.2-3B-Instruct --out runs/clue-llama-3b
    python -m finetune.train_lora --base unsloth/Meta-Llama-3.1-8B-Instruct --out runs/clue-llama-8b --load-4bit

- 기본 모델 이름의 unsloth/ 사본은 Meta 원본과 같은 가중치이고, 허깅페이스 접근 승인 없이 받을 수 있습니다.
  Meta 원본(meta-llama/...)을 쓰려면 허깅페이스에서 라이선스 동의 후 `huggingface-cli login` 하세요.
- 손실(loss)은 정답(assistant) 부분에만 걸립니다(prompt-completion 형식).
- 학습이 끝나면 out/adapter(LoRA)와 out/merged(병합 모델)를 저장합니다. Ollama 로 쓰는 법은 finetune/README.md.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from datasets import load_dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer
from trl import SFTConfig, SFTTrainer

DATA = Path(__file__).resolve().parent.parent / "data" / "finetune"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="unsloth/Llama-3.2-3B-Instruct")
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--out", type=Path, default=Path("runs/clue-llama"))
    ap.add_argument("--tasks", default="write,solve,parse", help="학습할 과제(쉼표 구분)")
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--max-length", type=int, default=4096)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lora-r", type=int, default=16)
    ap.add_argument("--load-4bit", action="store_true", help="QLoRA (bitsandbytes 필요, CUDA 전용)")
    ap.add_argument("--max-steps", type=int, default=-1, help="스모크 테스트용")
    ap.add_argument("--no-merge", action="store_true")
    a = ap.parse_args()

    tasks = set(a.tasks.split(","))
    ds = load_dataset("json", data_files={"train": str(a.data / "train.jsonl"), "val": str(a.data / "val.jsonl")})
    ds = ds.filter(lambda r: r["task"] in tasks).remove_columns(["task", "story_id"])

    cuda = torch.cuda.is_available()
    bf16 = cuda and torch.cuda.is_bf16_supported()
    dtype = torch.bfloat16 if bf16 else (torch.float16 if cuda else torch.float32)
    kwargs: dict = {"dtype": dtype}
    if a.load_4bit:
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype, bnb_4bit_use_double_quant=True
        )
        kwargs["device_map"] = "auto"
    tok = AutoTokenizer.from_pretrained(a.base)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(a.base, **kwargs)

    peft_cfg = LoraConfig(
        r=a.lora_r,
        lora_alpha=a.lora_r * 2,
        lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        task_type="CAUSAL_LM",
    )
    cfg = SFTConfig(
        output_dir=str(a.out),
        num_train_epochs=a.epochs,
        max_steps=a.max_steps,
        learning_rate=a.lr,
        lr_scheduler_type="cosine",
        warmup_steps=10,
        per_device_train_batch_size=a.batch,
        per_device_eval_batch_size=a.batch,
        gradient_accumulation_steps=a.grad_accum,
        gradient_checkpointing=cuda,
        max_length=a.max_length,
        bf16=bf16,
        fp16=cuda and not bf16,
        logging_steps=5,
        eval_strategy="steps" if a.max_steps < 0 else "no",
        eval_steps=50,
        save_strategy="no",
        report_to="none",
        completion_only_loss=True,
    )
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["val"], processing_class=tok, peft_config=peft_cfg)
    result = trainer.train()
    metrics = {"train_loss": result.training_loss}
    if a.max_steps < 0 or len(ds["val"]) <= 8:
        metrics.update(trainer.evaluate())
    a.out.mkdir(parents=True, exist_ok=True)
    trainer.model.save_pretrained(a.out / "adapter")
    tok.save_pretrained(a.out / "adapter")
    if not a.no_merge and not a.load_4bit:
        merged = trainer.model.merge_and_unload()
        merged.save_pretrained(a.out / "merged")
        tok.save_pretrained(a.out / "merged")
    (a.out / "metrics.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()
