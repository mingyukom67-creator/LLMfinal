"""MuSR 사실 ↔ 이야기 문장 정렬기(보조 파서).

musr.py 는 추론 트리만 읽습니다. 트리의 근거 문장은 이야기에서 다른 말로 풀어 쓰여 있어(약 98%가 원문과 다름)
그대로 쓰면 모델이 이야기에 없는 문장을 지어내도록 배웁니다. 이 모듈은 각 근거를 이야기의 가장 비슷한 문장(들)에
붙여 '이야기 속 실제 단서 문장'과 정렬 점수를 남기고, 이야기에 드러나지 않은 사실을 표시합니다.
외부 모델 없이 내용어 겹침(어간 + 동의어 일부)으로 계산합니다.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from free_model.musr import CaseSkeleton

_STOP = set(
    "a an the and or but if of to in on at by for with from as is are was were be been being has have had do does did "
    "that this these those it its he she they them his her their him who whom which what when where why how not no "
    "so than then there here also very just about into over after before during while because would could should may "
    "might can will shall up out off s t".split()
)
_SYN = {
    "murder": "kill", "killed": "kill", "killing": "kill", "victim": "kill",
    "purchase": "buy", "purchasing": "buy", "bought": "buy",
    "saw": "see", "seen": "see", "witness": "see", "witnesses": "see", "spotted": "see", "noticed": "see",
    "argue": "argu", "arguing": "argu", "argument": "argu", "altercation": "argu", "fight": "argu", "quarrel": "argu",
    "house": "home", "residence": "home", "apartment": "home",
}


def _stem(w: str) -> str:
    w = _SYN.get(w, w)
    for suf in ("ingly", "edly", "ing", "ed", "es", "ly", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return _SYN.get(w[: -len(suf)], w[: -len(suf)])
    return w


def tokens(text: str, names: set[str] = frozenset()) -> set[str]:
    ws = re.findall(r"[a-z']+", text.lower())
    return {_stem(w.strip("'")) for w in ws if w not in _STOP and w not in names and len(w) > 2}


def sentences(story: str) -> list[str]:
    parts = re.split(r"(?<=[.!?\"”])\s+(?=[A-Z\"“])", " ".join(story.split()))
    return [p.strip() for p in parts if len(p.strip()) > 3]


class Alignment(BaseModel):
    evidence: str
    sentence: str | None
    sentence_index: int | None
    score: float  # 0~1, 근거 내용어 중 문장에 나온 비율


class AlignedFact(BaseModel):
    suspect: str
    kind: str
    claim: str
    alignments: list[Alignment]

    @property
    def grounded(self) -> bool:
        return any(a.sentence is not None for a in self.alignments)


THRESHOLD = 0.55


def align_case(sk: CaseSkeleton, story: str, threshold: float = THRESHOLD) -> list[AlignedFact]:
    sents = sentences(story)
    # 이름은 점수에서 빼고, 해당 용의자 이름이 그 문장이나 앞 2문장에 있을 때만 후보로 봄.
    names = {w.lower() for s in sk.suspects for w in s.name_en.split()} | {w.lower() for w in sk.victim.split()}
    stoks = [tokens(s, names) for s in sents]
    out: list[AlignedFact] = []
    for s in sk.suspects:
        first = s.name_en.split()[0].lower()
        others = {o.name_en.split()[0].lower() for o in sk.suspects if o is not s}
        for p in s.pillars:
            for f in p.facts:
                als = []
                for ev in f.evidence:
                    et = tokens(ev, names)
                    best, bi = 0.0, None
                    for i, st in enumerate(stoks):
                        if not et:
                            break
                        sc = len(et & st) / len(et)
                        near = " ".join(sents[max(0, i - 2) : i + 1]).lower()
                        own = sents[i].lower()
                        if first not in near or (first not in own and any(o in own for o in others)):
                            continue  # 해당 용의자 이야기가 아닌(다른 용의자를 가리키는) 문장은 제외
                        if sc > best:
                            best, bi = sc, i
                    ok = best >= threshold and bi is not None
                    als.append(
                        Alignment(
                            evidence=ev,
                            sentence=sents[bi] if ok else None,
                            sentence_index=bi if ok else None,
                            score=round(min(best, 1.0), 3),
                        )
                    )
                out.append(AlignedFact(suspect=s.name_en, kind=p.kind, claim=f.claim, alignments=als))
    return out


def coverage(facts: list[AlignedFact]) -> dict:
    ev = [a for f in facts for a in f.alignments]
    return {
        "evidence": len(ev),
        "grounded_evidence": sum(a.sentence is not None for a in ev),
        "facts": len(facts),
        "grounded_facts": sum(f.grounded for f in facts),
    }
