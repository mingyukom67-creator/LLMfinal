"""MuSR 살인 미스터리 → Llama 파인튜닝(SFT) 데이터.

  write   추리 뼈대(용의자별 수단·동기·기회·헛다리 사실) → 그 사실을 빠짐없이 녹인 추리 이야기
  solve   이야기 + 용의자 → {"culprit", "reasoning"} JSON
  parse   이야기 → 용의자별 수단·동기·기회·헛다리 (이야기 원문 인용) JSON

파서 선택 (--parser):
  grounded (기본) free_model/grounded.py — 트리 근거를 용의자 챕터의 실제 문장에 맞춰, 이야기에 있는 근거만 씀.
                  write 입력에서 이야기에 거의 안 나오는 알리바이를 빼고, parse 정답은 원문 인용.
  tree            트리 근거를 그대로 씀(이전 방식).
  (코디네이터 정렬기 버전은 finetune/build_dataset_align.py 로 따로 보관)

같은 이야기가 학습·검증에 나뉘어 들어가지 않도록 이야기 단위로 나눕니다(검증 10%).

    python -m finetune.build_dataset --musr murder_mystery.json --out data/finetune
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from free_model.grounded import GroundedCase, GroundedSuspect, ground_story, is_grounded_usable
from free_model.musr import CaseSkeleton, SuspectSkeleton, is_usable, parse_story
from free_model.musr_align import align_case, coverage

SYS_WRITE = (
    "You are a mystery writer. Write a detective story that weaves in EVERY given fact naturally, "
    "without changing who has means, motive and opportunity. Never state who the murderer is."
)
SYS_SOLVE = (
    "You are a careful detective. The murderer is the only suspect with means, motive AND opportunity. "
    "First check every suspect one by one for means, motive and opportunity, citing the story; only then decide. "
    'Answer with JSON {"reasoning": <step-by-step check of each suspect>, "culprit": <name>}.'
)
SYS_PARSE = (
    "Extract the reasoning structure of the mystery. For each suspect list the facts that show means, motive, "
    "opportunity, and suspicious-but-irrelevant facts. Answer with JSON only."
)
SYS_PARSE_QUOTE = (
    "Extract the reasoning structure of the mystery. For each suspect, quote the sentences from the story that show "
    "means, motive, opportunity, and suspicious-but-irrelevant facts. Answer with JSON only."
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
                {"role": "user", "content": "Facts to include:\n" + json.dumps(struct, ensure_ascii=False, indent=1)},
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
            "completion": [{"role": "assistant", "content": json.dumps({"reasoning": _reasoning(sk), "culprit": sk.culprit.name_en}, ensure_ascii=False)}],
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


KINDS = ("means", "motive", "opportunity", "suspicious")


def _g_facts(s: GroundedSuspect, kind: str) -> list[str]:
    return [f.evidence for f in getattr(s, kind)]


def _g_reasoning(g: GroundedCase) -> str:
    """용의자 순서대로(범인 여부와 무관하게) 수단·동기·기회를 하나씩 따진 뒤 결론. 결론 전에는 범인을 말하지 않음."""
    parts = []
    for s in g.suspects:
        checks = []
        for k in ("means", "motive", "opportunity"):
            facts = _g_facts(s, k)
            checks.append(f"{k}: yes ({facts[0]})" if facts else f"{k}: no evidence")
        line = f"{s.name} - " + "; ".join(checks)
        if s.suspicious:
            line += f"; suspicious but irrelevant: {s.suspicious[0].evidence.rstrip('.')}"
        parts.append(line + ".")
    c = g.culprit
    others = [s.name for s in g.innocents]
    parts.append(f"Only {c.name} has all three; {', '.join(others)} lacks at least one. So the murderer is {c.name}.")
    return " ".join(parts)


def examples_for_grounded(g: GroundedCase) -> list[dict]:
    """근거 맞추기 파서 버전: 이야기에 실제로 나오는 증거만 사용.
    write 입력에서 이야기에 없는 알리바이는 빼고, parse 정답은 이야기 원문 인용문(quote)으로."""
    story = g.story
    names = [s.name for s in g.suspects]
    struct = {
        "victim": g.victim,
        "crime_scene": g.crime_scene,
        "weapon": g.weapon,
        "suspects": [
            {"name": s.name, **({"role": s.role} if s.role_in_story else {}), **{k: _g_facts(s, k) for k in KINDS}}
            for s in g.suspects
        ],
    }
    parse_target = {
        "suspects": [
            {
                "name": s.name,
                "has_means": s.has("means"),
                "has_motive": s.has("motive"),
                "has_opportunity": s.has("opportunity"),
                **{k: [f.quote for f in getattr(s, k)] for k in KINDS},
            }
            for s in g.suspects
        ]
    }
    return [
        {
            "task": "write",
            "story_id": g.id,
            "prompt": [
                {"role": "system", "content": SYS_WRITE},
                {"role": "user", "content": "Facts to include:\n" + json.dumps(struct, ensure_ascii=False, indent=1)},
            ],
            "completion": [{"role": "assistant", "content": story}],
        },
        {
            "task": "solve",
            "story_id": g.id,
            "prompt": [
                {"role": "system", "content": SYS_SOLVE},
                {"role": "user", "content": f"{story}\n\nSuspects: {', '.join(names)}\nWho is the most likely murderer?"},
            ],
            "completion": [{"role": "assistant", "content": json.dumps({"reasoning": _g_reasoning(g), "culprit": g.culprit.name}, ensure_ascii=False)}],
        },
        {
            "task": "parse",
            "story_id": g.id,
            "prompt": [
                {"role": "system", "content": SYS_PARSE_QUOTE},
                {"role": "user", "content": f"{story}\n\nSuspects: {', '.join(names)}"},
            ],
            "completion": [{"role": "assistant", "content": json.dumps(parse_target, ensure_ascii=False)}],
        },
    ]


def build(musr_path: Path, out_dir: Path, val_ratio: float = 0.1, seed: int = 0, parser: str = "grounded") -> dict:
    stories = json.loads(musr_path.read_text(encoding="utf-8"))
    rows: list[dict] = []
    align_tot: dict[str, int] = {}
    ground_tot: dict[str, int] = {}
    skipped = 0
    for i, st in enumerate(stories):
        try:
            if parser == "grounded":
                sk, g = ground_story(i, st)
            else:
                sk = parse_story(i, st)
        except (KeyError, IndexError, ValueError):
            skipped += 1
            continue
        if not is_usable(sk)[0]:
            skipped += 1
            continue
        for k, v in coverage(align_case(sk, st["context"].strip())).items():
            align_tot[k] = align_tot.get(k, 0) + v
        if parser == "grounded":
            for gs in g.suspects:
                for k in KINDS:
                    for f in getattr(gs, k):
                        ground_tot[f"grounded_{f.source}"] = ground_tot.get(f"grounded_{f.source}", 0) + 1
                ground_tot["dropped"] = ground_tot.get("dropped", 0) + gs.dropped
            if not is_grounded_usable(sk, g)[0]:
                skipped += 1
                continue
        rows.extend(examples_for_grounded(g) if parser == "grounded" else examples_for(sk, st["context"].strip()))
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
        "parser": parser,
        "alignment": align_tot,  # musr_align 기준 (참고용)
        "grounding": ground_tot,  # grounded 파서 기준 (실제 학습 데이터에 쓰임)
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
    ap.add_argument("--parser", choices=["grounded", "tree"], default="grounded")
    a = ap.parse_args()
    print(json.dumps(build(a.musr, a.out, a.val_ratio, parser=a.parser), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
