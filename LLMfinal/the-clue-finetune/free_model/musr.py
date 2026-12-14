"""MuSR 살인 미스터리 데이터 → 사건 뼈대(skeleton) 파서. LLM 없이 규칙으로만 트리를 읽습니다."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

MUSR_URL = "https://raw.githubusercontent.com/Zayne-sprague/MuSR/main/datasets/murder_mystery.json"

PillarKind = Literal["means", "motive", "opportunity", "suspicious"]


class Fact(BaseModel):
    claim: str
    evidence: list[str]
    reasoning: str | None = None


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
    suspects: list[SuspectSkeleton]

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
