"""검증 세트 parse 과제에서 용의자별 수단·동기·기회 유무(has_*)를 맞히는 비율.

이야기마다 용의자 2명 × 3요소 = 6개 판별. 출력이 JSON 형식이 아니거나 잘려서 값을 못 읽으면 틀린 것으로 셉니다.

    python -m finetune.eval_parse --model runs/clue-llama-3b-v2/merged --limit 24
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

DATA = Path(__file__).resolve().parent.parent / "data" / "finetune" / "val.jsonl"
KINDS = ("means", "motive", "opportunity")


def read_flags(text: str, name: str) -> dict[str, bool] | None:
    """출력에서 이 용의자의 has_means/has_motive/has_opportunity 를 읽음(JSON 이 잘려도 앞부분만으로)."""
    m = re.search(r'"name"\s*:\s*"' + re.escape(name) + r'"(.*?)(?="name"\s*:|$)', text, re.S)
    if not m:
        return None
    out = {}
    for k in KINDS:
        v = re.search(rf'"has_{k}"\s*:\s*(true|false)', m.group(1))
        if not v:
            return None
        out[k] = v.group(1) == "true"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-new-tokens", type=int, default=1024)
    a = ap.parse_args()

    rows = [json.loads(l) for l in a.data.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r["task"] == "parse"]
    if a.limit:
        rows = rows[: a.limit]
    tok = AutoTokenizer.from_pretrained(a.model)
    dtype = torch.float16 if torch.cuda.is_available() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(a.model, dtype=dtype, device_map="auto" if torch.cuda.is_available() else None)
    model.eval()

    correct = total = parsed = culprit_ok = 0
    for r in rows:
        gold = json.loads(r["completion"][0]["content"])["suspects"]
        ids = tok.apply_chat_template(r["prompt"], add_generation_prompt=True, return_tensors="pt", return_dict=True).to(model.device)
        with torch.no_grad():
            out = model.generate(**ids, max_new_tokens=a.max_new_tokens, do_sample=False, pad_token_id=tok.pad_token_id or tok.eos_token_id)
        text = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        story_ok = True
        for g in gold:
            flags = read_flags(text, g["name"])
            parsed += flags is not None
            for k in KINDS:
                total += 1
                hit = flags is not None and flags[k] == g[f"has_{k}"]
                correct += hit
                story_ok &= hit
        culprit_ok += story_ok
    print(
        json.dumps(
            {
                "model": a.model,
                "n_stories": len(rows),
                "flag_accuracy": round(correct / max(1, total), 3),  # 6개 판별 각각
                "story_all_correct": round(culprit_ok / max(1, len(rows)), 3),  # 6개 모두 맞힌 이야기 비율
                "suspects_parsed": round(parsed / max(1, 2 * len(rows)), 3),  # 형식대로 읽힌 용의자 비율
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
