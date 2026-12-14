"""Ollama 에 등록한 모델로 검증 세트 solve 정답률을 잽니다(/api/chat, temperature 0). eval_solve 와 같은 문항·채점.

    python -m finetune.eval_ollama --model clue-llama --limit 24
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import httpx

DATA = Path(__file__).resolve().parent.parent / "data" / "finetune" / "val.jsonl"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="clue-llama")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-new-tokens", type=int, default=512)
    a = ap.parse_args()

    rows = [json.loads(l) for l in a.data.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r["task"] == "solve"]
    if a.limit:
        rows = rows[: a.limit]
    correct = 0
    t0 = time.time()
    with httpx.Client(timeout=600) as c:
        for r in rows:
            gold = json.loads(r["completion"][0]["content"])["culprit"]
            res = c.post(
                f"{a.url}/api/chat",
                json={
                    "model": a.model,
                    "messages": r["prompt"],
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": a.max_new_tokens},
                },
            )
            res.raise_for_status()
            text = res.json()["message"]["content"]
            m = re.findall(r'"culprit"\s*:\s*"([^"]+)"', text)
            guess = m[-1] if m else text[-40:]
            correct += guess.strip().lower() == gold.lower()
    print(json.dumps({"model": a.model, "n": len(rows), "accuracy": round(correct / max(1, len(rows)), 3), "seconds": round(time.time() - t0, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
