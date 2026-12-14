"""MuSR 살인 미스터리 → Llama 파인튜닝(SFT) 데이터.

MuSR 의 정답 추리 트리와 원문 이야기를 그대로 정답(label)으로 쓰는 과제 3가지를 만듭니다.
모두 무료 모델 파이프라인에서 Llama 가 맡는 일과 같은 모양입니다.

  write   추리 뼈대(용의자별 수단·동기·기회·헛다리 사실) → 그 사실을 빠짐없이 녹인 추리 이야기
          (3단계 '사건 각색'에 해당: 구조를 지키며 글을 쓰는 능력)
  solve   이야기 + 용의자 → {"culprit", "reasoning"} JSON
          (5단계 Solver 에 해당: 수단·동기·기회를 모두 가진 사람을 찾는 능력)
  parse   이야기 → 용의자별 수단·동기·기회 사실과 헛다리 JSON
          (이야기에서 추리 구조를 뽑아내는 능력. 생성 결과 자체 점검에 씀)

같은 이야기가 학습·검증에 나뉘어 들어가지 않도록 이야기 단위로 나눕니다(검증 10%).

    python -m finetune.build_dataset --musr murder_mystery.json --out data/finetune
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from free_model.musr import CaseSkeleton, SuspectSkeleton, is_usable, parse_story
from free_model.musr_align import align_case, coverage

SYS_WRITE = (
    "You are a mystery writer. Write a detective story that weaves in EVERY given fact naturally, "
    "without changing who has means, motive and opportunity. Never state who the murderer is."
)
SYS_SOLVE = (
    "You are a careful detective. The murderer is the only suspect with means, motive AND opportunity. "
    'Answer with JSON {"culprit": <name>, "reasoning": <short reasoning>}.'
)
SYS_PARSE = (
    "Extract the reasoning structure of the mystery. For each suspect list the facts that show means, motive, "
    "opportunity, and suspicious-but-irrelevant facts. Answer with JSON only."
)


def _facts(s: SuspectSkeleton, kind: str) -> list[str]:
    p = s.pillar(kind)  # type: ignore[arg-type]
    return [ev for f in p.facts for ev in f.evidence] if p else []


def _structure(sk: CaseSkeleton) -> dict:
    return {
        "victim": sk.victim,
        "crime_scene": sk.crime_scene,
        "weapon": sk.weapon,
        "suspects": [
            {
                "name": s.name_en,
                "role": s.role,
                "claimed_alibi": s.alibi,
                "means": _facts(s, "means"),
                "motive": _facts(s, "motive"),
                "opportunity": _facts(s, "opportunity"),
                "suspicious": _facts(s, "suspicious"),
            }
            for s in sk.suspects
        ],
    }


def _reasoning(sk: CaseSkeleton) -> str:
    c = sk.culprit
    parts = [
        f"{c.name_en} has means ({_facts(c, 'means')[0]}), opportunity ({_facts(c, 'opportunity')[0]}) "
        f"and motive ({_facts(c, 'motive')[0]})."
    ]
    for s in sk.innocents:
        missing = [k for k in ("means", "motive", "opportunity") if not getattr(s, k)]
        sus = _facts(s, "suspicious")
        line = f"{s.name_en} lacks {', '.join(missing)}"
        if sus:
            line += f"; '{sus[0]}' is suspicious but does not prove the crime"
        parts.append(line + ".")
    return " ".join(parts)


def examples_for(sk: CaseSkeleton, story: str) -> list[dict]:
    names = [s.name_en for s in sk.suspects]
    struct = _structure(sk)
    # 정렬기로 찾은 '이야기 속 실제 문장'(정답 근거)을 parse 정답에 넣어, 지어낸 문장이 아니라 원문을 인용하게 학습.
    quotes: dict[str, list[str]] = {n: [] for n in names}
    for f in align_case(sk, story):
        for a in f.alignments:
            if a.sentence and a.sentence not in quotes[f.suspect]:
                quotes[f.suspect].append(a.sentence)
    hidden = {**struct, "suspects": [{k: v for k, v in s.items()} for s in struct["suspects"]]}
    parse_target = {
        "suspects": [
            {
                "name": s["name"],
                "has_means": bool(s["means"]),
                "has_motive": bool(s["motive"]),
                "has_opportunity": bool(s["opportunity"]),
                "means": s["means"],
                "motive": s["motive"],
                "opportunity": s["opportunity"],
                "suspicious": s["suspicious"],
                "story_quotes": quotes[s["name"]],
            }
            for s in struct["suspects"]
        ]
    }
    return [
        {
            "task": "write",
            "story_id": sk.id,
            "prompt": [
                {"role": "system", "content": SYS_WRITE},
                {"role": "user", "content": "Facts to include:\n" + json.dumps(hidden, ensure_ascii=False, indent=1)},
            ],
            "completion": [{"role": "assistant", "content": story}],
        },
        {
            "task": "solve",
            "story_id": sk.id,
            "prompt": [
                {"role": "system", "content": SYS_SOLVE},
                {"role": "user", "content": f"{story}\n\nSuspects: {', '.join(names)}\nWho is the most likely murderer?"},
            ],
            "completion": [{"role": "assistant", "content": json.dumps({"culprit": sk.culprit.name_en, "reasoning": _reasoning(sk)}, ensure_ascii=False)}],
        },
        {
            "task": "parse",
            "story_id": sk.id,
            "prompt": [
                {"role": "system", "content": SYS_PARSE},
                {"role": "user", "content": f"{story}\n\nSuspects: {', '.join(names)}"},
            ],
            "completion": [{"role": "assistant", "content": json.dumps(parse_target, ensure_ascii=False)}],
        },
    ]


def build(musr_path: Path, out_dir: Path, val_ratio: float = 0.1, seed: int = 0) -> dict:
    stories = json.loads(musr_path.read_text(encoding="utf-8"))
    rows: list[dict] = []
    align_tot: dict[str, int] = {}
    skipped = 0
    for i, st in enumerate(stories):
        try:
            sk = parse_story(i, st)
        except (KeyError, IndexError, ValueError):
            skipped += 1
            continue
        if not is_usable(sk)[0]:
            skipped += 1
            continue
        rows.extend(examples_for(sk, st["context"].strip()))
        for k, v in coverage(align_case(sk, st["context"].strip())).items():
            align_tot[k] = align_tot.get(k, 0) + v
    ids = sorted({r["story_id"] for r in rows})
    random.Random(seed).shuffle(ids)
    val_ids = set(ids[: max(1, int(len(ids) * val_ratio))])
    train = [r for r in rows if r["story_id"] not in val_ids]
    val = [r for r in rows if r["story_id"] in val_ids]
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, part in (("train", train), ("val", val)):
        with (out_dir / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    stats = {
        "alignment": align_tot,
        "stories": len(ids),
        "skipped": skipped,
        "train": len(train),
        "val": len(val),
        "by_task": {t: sum(r["task"] == t for r in rows) for t in ("write", "solve", "parse")},
    }
    (out_dir / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--musr", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/finetune"))
    ap.add_argument("--val-ratio", type=float, default=0.1)
    a = ap.parse_args()
    print(json.dumps(build(a.musr, a.out, a.val_ratio), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
