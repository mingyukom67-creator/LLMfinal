"""기본 가중치를 보존하며 사건 도입부 출력 형식을 LoRA로 학습한다."""
import argparse
import json
import os
from pathlib import Path

from .backend import ROOT, model_source
from .catalog import MODEL_ID, MODEL_REVISION
from .dataset import build_dataset


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", type=int, default=60)
    parser.add_argument("--out", type=Path, default=ROOT / "models" / "case-lora")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    if args.steps < 1:
        parser.error("--steps는 양수여야 합니다.")
    os.environ.setdefault("HF_HOME", str(ROOT / ".cache/huggingface"))
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("HF_HUB_OFFLINE", "1" if Path(model_source()).exists() else "0")
    import torch
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments, set_seed
    from .compat import enable_kanana_compatibility

    enable_kanana_compatibility()

    if not torch.cuda.is_available():
        raise RuntimeError("이 학습 설정은 CUDA GPU용입니다. 생성은 CPU에서도 가능합니다.")
    torch.set_num_threads(8)
    set_seed(20261201)
    if not (args.data / "train.jsonl").exists():
        build_dataset(args.data)
    source = model_source()
    kwargs = {"local_files_only": Path(source).exists(), "trust_remote_code": False}
    if source == MODEL_ID:
        kwargs["revision"] = MODEL_REVISION
    tok = AutoTokenizer.from_pretrained(source, **kwargs)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    max_tokens = 1536

    def read_data(split):
        rows = []
        for line in (args.data / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            chat = record["messages"]
            prefix = tok.apply_chat_template(chat[:-1], tokenize=True, add_generation_prompt=True, return_dict=False)
            full = tok.apply_chat_template(chat, tokenize=True, add_generation_prompt=False, return_dict=False)
            if full[:len(prefix)] != prefix:
                raise ValueError("채팅 템플릿의 프롬프트 경계가 일치하지 않습니다.")
            if len(full) > max_tokens:
                raise ValueError(f"{record['id']}: 토큰 길이가 {max_tokens}을 넘습니다. 잘라서 학습하지 않습니다.")
            rows.append({"input_ids": full, "attention_mask": [1] * len(full), "labels": [-100] * len(prefix) + full[len(prefix):]})
        return Dataset.from_list(rows)

    train_data, val_data = read_data("train"), read_data("validation")
    print(json.dumps({"train": len(train_data), "validation": len(val_data), "max_tokens": max(map(len, train_data["input_ids"]))}), flush=True)

    def collate(rows):
        length = max(len(r["input_ids"]) for r in rows)
        return {key: torch.tensor([r[key] + [pad] * (length - len(r[key])) for r in rows])
                for key, pad in [("input_ids", tok.pad_token_id), ("attention_mask", 0), ("labels", -100)]}

    bf16 = torch.cuda.is_bf16_supported()
    model = AutoModelForCausalLM.from_pretrained(source, dtype=torch.bfloat16 if bf16 else torch.float16,
                                               attn_implementation="sdpa", **kwargs)
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05,
                                           target_modules=["q_proj", "k_proj", "v_proj", "o_proj"], task_type="CAUSAL_LM"))
    model.enable_input_require_grads()
    model.print_trainable_parameters()
    cfg = TrainingArguments(output_dir=str(ROOT / "runs" / "training"), max_steps=args.steps,
                            per_device_train_batch_size=1, per_device_eval_batch_size=1,
                            gradient_accumulation_steps=2, learning_rate=1e-4, lr_scheduler_type="cosine",
                            warmup_steps=4, bf16=bf16, fp16=not bf16, gradient_checkpointing=True,
                            logging_steps=5, save_strategy="no", eval_strategy="no", report_to="none",
                            dataloader_num_workers=0, optim="adamw_torch", seed=20261201)
    trainer = Trainer(model=model, args=cfg, train_dataset=train_data, eval_dataset=val_data,
                      data_collator=collate, processing_class=tok)
    result = trainer.train()
    evaluation = trainer.evaluate()
    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out, safe_serialization=True)
    tok.save_pretrained(args.out)
    metrics = {"base_model": MODEL_ID, "revision": MODEL_REVISION, "steps": args.steps,
               "train_examples": len(train_data), "validation_examples": len(val_data),
               "train_loss": result.training_loss, **evaluation,
               "train_runtime": result.metrics.get("train_runtime"),
               "purpose": "한국어 사건 도입부 JSON 형식과 문체 적응", "data_type": "authored_synthetic",
               "limitations": "추리 능력 전체를 학습한 모델은 아님. 논리 구조는 코드로 생성/검사함."}
    (args.out / "training_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
