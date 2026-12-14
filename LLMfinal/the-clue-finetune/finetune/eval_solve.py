"""검증 세트 solve 과제에서 범인을 맞히는 비율. 파인튜닝 전후 비교용."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

DATA = Path(__file__).resolve().parent.parent / "data" / "finetune" / "val.jsonl"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-new-tokens", type=int, default=256)
    a = ap.parse_args()

    rows = [json.loads(l) for l in a.data.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r["task"] == "solve"]
    if a.limit:
        rows = rows[: a.limit]
    tok = AutoTokenizer.from_pretrained(a.model)
    dtype = torch.float16 if torch.cuda.is_available() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(a.model, dtype=dtype, device_map="auto" if torch.cuda.is_available() else None)
    model.eval()

    correct = 0
    for r in rows:
        gold = json.loads(r["completion"][0]["content"])["culprit"]
        ids = tok.apply_chat_template(r["prompt"], add_generation_prompt=True, return_tensors="pt", return_dict=True).to(model.device)
        with torch.no_grad():
            out = model.generate(**ids, max_new_tokens=a.max_new_tokens, do_sample=False, pad_token_id=tok.pad_token_id or tok.eos_token_id)
        text = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        m = re.search(r'"culprit"\s*:\s*"([^"]+)"', text)
        guess = m.group(1) if m else text[:40]
        correct += guess.strip().lower() == gold.lower()
    acc = correct / max(1, len(rows))
    print(json.dumps({"model": a.model, "n": len(rows), "accuracy": round(acc, 3)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
