"""MuSR 살인 미스터리 데이터 → 사건 뼈대(skeleton) 파서.

MuSR(Sprague et al., ICLR 2024, MIT 라이선스)의 murder_mystery.json 은 이야기마다
용의자 2명의 추리 트리를 갖고 있습니다.

- 범인 트리: '수단(means)·기회(opportunity)·동기(motive)' 3기둥
- 무고한 용의자 트리: 3기둥 중 2개 + '수상한 점(red herring)' 1개

이 구조는 개발 명세의 "범인만 수단·동기·기회 3요소를 모두 갖게 하고, 무고한 용의자는
2개 + 의심 요소 1개" 규칙과 같습니다. 그래서 무료 모델은 추리 구조를 MuSR 에서 그대로
가져오고, Llama 는 한국어 동네 사건으로 각색만 하게 합니다.

이 파일은 LLM 없이 규칙으로만 트리를 읽습니다.

    python -m free_model.musr --input murder_mystery.json --out data/musr_skeletons.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

MUSR_URL = "https://raw.githubusercontent.com/Zayne-sprague/MuSR/main/datasets/murder_mystery.json"

PillarKind = Literal["means", "motive", "opportunity", "suspicious"]


class Fact(BaseModel):
    """트리의 중간 사실 하나와 그것을 받치는 명시적 근거들."""

    claim: str
    evidence: list[str]  # 이야기 속에 직접 드러나는 사실(단서 후보)
    reasoning: str | None = None  # 상식 추론(왜 이 근거가 claim 을 뒷받침하는지)


class Pillar(BaseModel):
    kind: PillarKind
    claim: str
    facts: list[Fact]


class SuspectSkeleton(BaseModel):
    name_en: str
    role: str
    motive_type: str
    alibi: str
    red_herrings: list[str]
    is_culprit: bool
    means: bool
    motive: bool
    opportunity: bool
    pillars: list[Pillar]

    def pillar(self, kind: PillarKind) -> Pillar | None:
        return next((p for p in self.pillars if p.kind == kind), None)


class CaseSkeleton(BaseModel):
    id: str
    source_index: int
    victim: str
    crime_scene: str
    weapon: str
    suspects: list[SuspectSkeleton]  # 원본 2명(범인 1, 무고 1)

    @property
    def culprit(self) -> SuspectSkeleton:
        return next(s for s in self.suspects if s.is_culprit)

    @property
    def innocents(self) -> list[SuspectSkeleton]:
        return [s for s in self.suspects if not s.is_culprit]


def _clean(s: str) -> str:
    return " ".join(s.split()).strip()


def _pillar_kind(claim: str) -> PillarKind:
    c = claim.lower()
    if "has a means" in c:
        return "means"
    if "has a motive" in c:
        return "motive"
    if "has an opportunity" in c or "has opportunity" in c:
        return "opportunity"
    return "suspicious"


def _parse_fact(node: dict) -> Fact:
    explicit = [_clean(c["value"]) for c in node.get("children", []) if c.get("fact_type") == "explicit"]
    common = [_clean(c["value"]) for c in node.get("children", []) if c.get("fact_type") == "commonsense"]
    claim = _clean(node["value"])
    # 깊이가 얕은 트리는 중간 사실이 곧 잎(명시적 사실)이라 그 자체를 근거로 씁니다
    return Fact(claim=claim, evidence=explicit or [claim], reasoning=common[0] if common else None)


def _parse_pillar(node: dict) -> Pillar:
    kind = _pillar_kind(node["value"])
    claim = _clean(node["value"]).replace(" And this is suspicious.", "")
    facts = [_parse_fact(c) for c in node.get("children", []) if c.get("fact_type") == "explicit"]
    return Pillar(kind=kind, claim=claim, facts=facts)


def parse_story(index: int, story: dict) -> CaseSkeleton:
    q = story["questions"][0]
    data = q["intermediate_data"][0]
    victim = data["victim_info"]
    suspects: list[SuspectSkeleton] = []
    for s in data["suspect_info"]:
        info = s["suspect_info"]
        root = s["used_tree"]["root_structure"][0]
        pillars = [_parse_pillar(c) for c in root.get("children", []) if c.get("fact_type") == "explicit"]
        kinds = {p.kind for p in pillars}
        suspects.append(
            SuspectSkeleton(
                name_en=info["suspect"],
                role=info.get("role", ""),
                motive_type=info.get("motive", ""),
                alibi=info.get("alibi", ""),
                red_herrings=[_clean(r) for r in info.get("red_herrings", [])],
                is_culprit=bool(s["is_murderer"]),
                means="means" in kinds,
                motive="motive" in kinds,
                opportunity="opportunity" in kinds,
                pillars=pillars,
            )
        )
    # 정답 표시와 트리가 일치하는지 확인(범인은 3기둥, 무고는 2기둥)
    answer = q["choices"][q["answer"]]
    for sk in suspects:
        if sk.is_culprit != (sk.name_en == answer):
            raise ValueError(f"story {index}: 정답 표시와 범인 트리가 다름")
    return CaseSkeleton(
        id=f"musr_mm_{index:03d}",
        source_index=index,
        victim=victim["victim"],
        crime_scene=victim["crime_scene"],
        weapon=victim["murder_weapon"],
        suspects=suspects,
    )


def is_usable(sk: CaseSkeleton) -> tuple[bool, str]:
    """게임에 쓸 수 있는 뼈대인지 검사."""
    cul = [s for s in sk.suspects if s.is_culprit]
    inn = [s for s in sk.suspects if not s.is_culprit]
    if len(cul) != 1 or not inn:
        return False, "범인 1명·무고 1명 이상이 아님"
    c = cul[0]
    if not (c.means and c.motive and c.opportunity):
        return False, "범인이 3요소를 모두 갖지 않음"
    for s in inn:
        if sum([s.means, s.motive, s.opportunity]) != 2 or s.pillar("suspicious") is None:
            return False, f"무고한 {s.name_en} 이 '2요소 + 의심 1개' 구조가 아님"
    if any(len(p.facts) == 0 or any(len(f.evidence) == 0 for f in p.facts) for s in sk.suspects for p in s.pillars):
        return False, "근거 없는 사실이 있음"
    return True, ""


def parse_file(path: Path) -> tuple[list[CaseSkeleton], list[tuple[int, str]]]:
    stories = json.loads(path.read_text(encoding="utf-8"))
    ok: list[CaseSkeleton] = []
    skipped: list[tuple[int, str]] = []
    for i, st in enumerate(stories):
        try:
            sk = parse_story(i, st)
        except (KeyError, IndexError, ValueError) as e:
            skipped.append((i, f"파싱 실패: {e}"))
            continue
        usable, why = is_usable(sk)
        if usable:
            ok.append(sk)
        else:
            skipped.append((i, why))
    return ok, skipped


def load_skeletons(path: Path) -> list[CaseSkeleton]:
    return [CaseSkeleton.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description="MuSR murder_mystery.json → 사건 뼈대 JSONL")
    ap.add_argument("--input", required=True, type=Path, help=f"MuSR murder_mystery.json ({MUSR_URL})")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    ok, skipped = parse_file(a.input)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8") as f:
        for sk in ok:
            f.write(sk.model_dump_json() + "\n")
    print(f"뼈대 {len(ok)}개 저장 → {a.out}  (제외 {len(skipped)}개)")
    for i, why in skipped[:10]:
        print(f"  - #{i}: {why}")


if __name__ == "__main__":
    main()
