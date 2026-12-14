"""직접 작성한 소재와 문장 변형으로 만드는 소규모 합성 SFT 데이터."""
import json
from pathlib import Path

from .catalog import CATALOG, LOCATIONS, STYLES
from .planner import build_plan, validate_plan
from .prompts import authored_narrative, messages
from .schema import Narrative, Request


def build_dataset(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    splits = {"train": [], "validation": []}
    for cat_index, category in enumerate(CATALOG):
        for variant in range(3):
            # 세 번째 소재 전체는 학습에서 제외한다. 이름만 바꾼 무작위 분할을 피한다.
            split = "validation" if variant == 2 else "train"
            count = 3 if split == "validation" else 12
            for i in range(count):
                req = Request(category=category, location=LOCATIONS[i % len(LOCATIONS)],
                              suspects=3 + i % 3, style=STYLES[i % 3], seed=1000 * cat_index + 100 * variant + i)
                plan = build_plan(req, variant)
                assert not validate_plan(plan)
                answer = Narrative.model_validate(authored_narrative(plan, i))
                splits[split].append({"id": f"{cat_index}-{variant}-{i}", "category": category,
                                      "premise_group": f"{cat_index}-{variant}", "provenance": "authored_synthetic_v1",
                                      "messages": messages(plan) + [{"role": "assistant", "content": answer.model_dump_json()}]})
    for split, rows in splits.items():
        (out / f"{split}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    stats = {"counts": {k: len(v) for k, v in splits.items()}, "source": "직접 작성한 합성 소재 18개와 문장 패턴 3개",
             "split": "소재별 분리; 각 유형의 세 번째 소재는 검증 전용",
             "limitations": "소규모 형식 적응용. 문장 패턴을 공유하므로 검증 손실은 독립적인 문학성/추리성 평가가 아님."}
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


if __name__ == "__main__":
    print(json.dumps(build_dataset(Path(__file__).resolve().parent.parent / "data"), ensure_ascii=False, indent=2))
