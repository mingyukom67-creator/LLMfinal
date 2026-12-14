"""MuSR 사건 뼈대 + 이야기 본문 근거 맞추기(grounding).

musr.parse_story 는 트리를 빠짐없이 읽지만, 트리의 '증거' 문장이 실제 이야기에 그대로 나오지는 않습니다.
(이야기는 증거를 바꿔 쓴 것이고, 일부 잎은 일반 상식 문장이거나 '>>' 같은 찌꺼기가 붙어 있음.
알리바이 필드는 이야기에 거의 나오지 않음.)

이 모듈은 용의자별 챕터(used_chapter)에서 각 증거와 가장 잘 맞는 1~2문장을 찾아
- 근거가 이야기에 있는 증거만 남기고 (grounded)
- 이야기 속 원문 문장(quote)을 함께 붙입니다.
규칙 기반이라 LLM 이 필요 없습니다.
"""

from __future__ import annotations

import math
import re

from pydantic import BaseModel

from free_model.musr import CaseSkeleton, parse_story
from free_model.musr_align import align_case

STOP = set(
    "about above after again against their there these those which while would could should being having "
    "because before below between during other under until where whose itself himself herself themselves "
    "something someone anyone everyone often always never really still since also into from with that this "
    "they them then than were what when have been will your".split()
)


def clean_text(s: str) -> str:
    s = re.sub(r"^[>\-\*\s]+", "", s)
    return " ".join(s.split()).strip()


def _stem(w: str) -> str:
    for suf in ("ingly", "edly", "ing", "ied", "ies", "ed", "es", "ly", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _toks(s: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z']+", s.lower().replace("'s", "")) if len(w) > 3 and w not in STOP}


def split_sentences(text: str) -> list[str]:
    parts = re.split(r'(?:(?<=[.!?])|(?<=[.!?]["”’]))\s+(?=["“A-Z])|\n+', text)
    return [clean_text(p) for p in parts if len(clean_text(p)) > 3]


def best_quote(
    evidence: str, sentences: list[str], idf: dict[str, float] | None = None, names: set[str] = frozenset()
) -> tuple[str, float]:
    """증거 단어가 문장(또는 연속 2문장)에 얼마나 들어있는지(희귀 단어 가중 재현율)로 가장 맞는 원문을 찾음.
    이야기 전체에 흔한 단어(흉기 등)는 가중치가 낮고, 인물 이름은 점수에서 뺌(원문은 대명사로 쓰는 경우가 많음)."""
    ev = _toks(evidence) - names
    if not ev:
        return "", 0.0
    idf = idf or {}
    w = {t: idf.get(t, 3.0) for t in ev}
    total = sum(w.values())
    toks = [_toks(s) - names for s in sentences]
    best, score = "", 0.0
    for i, t in enumerate(toks):
        for j in (i, i + 1):
            if j >= len(toks):
                continue
            span = t | toks[j] if j > i else t
            sc = sum(w[x] for x in ev & span) / total
            if j > i:
                sc -= 0.05  # 한 문장으로 맞으면 그쪽을 선호
            if sc > score:
                best, score = " ".join(sentences[i : j + 1]), sc
    return best, round(max(score, 0.0), 3)


class GroundedFact(BaseModel):
    evidence: str
    quote: str
    score: float
    source: str = "idf"  # idf = 이 모듈, align = musr_align 보조


class GroundedSuspect(BaseModel):
    name: str
    role: str
    role_in_story: bool
    is_culprit: bool
    means: list[GroundedFact]
    motive: list[GroundedFact]
    opportunity: list[GroundedFact]
    suspicious: list[GroundedFact]
    dropped: int  # 이야기에서 근거를 못 찾아 뺀 증거 수

    def has(self, kind: str) -> bool:
        return bool(getattr(self, kind))


class GroundedCase(BaseModel):
    id: str
    victim: str
    crime_scene: str
    weapon: str
    story: str
    suspects: list[GroundedSuspect]

    @property
    def culprit(self) -> GroundedSuspect:
        return next(s for s in self.suspects if s.is_culprit)

    @property
    def innocents(self) -> list[GroundedSuspect]:
        return [s for s in self.suspects if not s.is_culprit]


def ground_story(index: int, story: dict, threshold: float = 0.5, chapter_threshold: float = 0.4) -> tuple[CaseSkeleton, GroundedCase]:
    sk = parse_story(index, story)
    ctx = story["context"].strip()
    chapters = {
        s["suspect_info"]["suspect"]: s.get("used_chapter", "") for s in story["questions"][0]["intermediate_data"][0]["suspect_info"]
    }
    all_sents = split_sentences(ctx)
    df: dict[str, int] = {}
    for sent in all_sents:
        for t in _toks(sent):
            df[t] = df.get(t, 0) + 1
    n = len(all_sents) + 1
    idf = {t: math.log(n / (1 + c)) + 1 for t, c in df.items()}
    names = {_stem(w) for w in _toks(" ".join([sk.victim, *(s.name_en for s in sk.suspects)]))}
    # 보조: 코디네이터 정렬기(musr_align, 이름 근접 조건)의 결과. 내 방식이 못 찾을 때만 씀.
    align_map: dict[tuple[str, str], tuple[str, float]] = {}
    for af in align_case(sk, ctx):
        for a in af.alignments:
            if a.sentence:
                align_map[(af.suspect, clean_text(a.evidence))] = (a.sentence, a.score)
    out: list[GroundedSuspect] = []
    for s in sk.suspects:
        ch_sents = split_sentences(chapters.get(s.name_en, "")) or all_sents
        buckets: dict[str, list[GroundedFact]] = {"means": [], "motive": [], "opportunity": [], "suspicious": []}
        dropped = 0
        for p in s.pillars:
            for f in p.facts:
                for ev in f.evidence:
                    ev = clean_text(ev)
                    q, sc = best_quote(ev, ch_sents, idf, names)
                    src = "idf"
                    ok = sc >= chapter_threshold  # 해당 용의자 챕터 안이면 조금 느슨하게
                    if not ok:  # 챕터 밖(도입부 등)에 있을 수도 있음 → 더 엄격하게
                        q2, sc2 = best_quote(ev, all_sents, idf, names)
                        if sc2 >= threshold:
                            q, sc, ok = q2, sc2, True
                    if not ok and (s.name_en, ev) in align_map:
                        (q, sc), src, ok = align_map[(s.name_en, ev)], "align", True
                    if not ok or kind_dupe(buckets[p.kind], q):
                        dropped += 1
                        continue
                    buckets[p.kind].append(GroundedFact(evidence=ev, quote=q, score=sc, source=src))
        out.append(
            GroundedSuspect(
                name=s.name_en,
                role=s.role,
                role_in_story=s.role.lower() in ctx.lower(),
                is_culprit=s.is_culprit,
                dropped=dropped,
                **buckets,
            )
        )
    return sk, GroundedCase(id=sk.id, victim=sk.victim, crime_scene=sk.crime_scene, weapon=sk.weapon, story=ctx, suspects=out)


def kind_dupe(facts: list[GroundedFact], quote: str) -> bool:
    return any(f.quote == quote for f in facts)


def is_grounded_usable(sk: CaseSkeleton, g: GroundedCase) -> tuple[bool, str]:
    """원래 뼈대의 수단/동기/기회 구조가 근거 맞추기 후에도 그대로 살아 있어야 함."""
    for s, gs in zip(sk.suspects, g.suspects):
        for k in ("means", "motive", "opportunity"):
            if getattr(s, k) != gs.has(k):
                return False, f"{s.name_en} 의 {k} 근거를 이야기에서 찾지 못함"
        if not s.is_culprit and not gs.suspicious:
            return False, f"{s.name_en} 의 의심 정황 근거를 이야기에서 찾지 못함"
    return True, ""
