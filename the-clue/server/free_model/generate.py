"""무료 모델 사건 생성기: MuSR 추리 뼈대 + Llama 각색.

명세의 사건 생성 파이프라인 중 3~6단계를 무료 등급으로 수행합니다.

    3 사건 설계   MuSR 뼈대에서 범인·수단·동기·기회·단서 순서를 코드로 정하고(build_plan),
                 Llama 가 한국어 동네 사건으로 각색합니다(Structured Output).
    4 규칙 검사   rules.check_case
    5 Solver 검증 정답을 모르는 Llama 가 3회 풀어 2회 이상 맞히면 통과
    6 문장·대사   3단계 호출에서 프롤로그·지식 카드·해설까지 함께 받아 호출 수를 줄입니다.

재설계는 최대 3회, 넘으면 GenerationFailed(→ games.status = failed).

    python -m free_model.generate --places examples/places.json --themes theft,missing --plan-only
    python -m free_model.generate --places examples/places.json --themes theft --out case.json
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from .llm import LlamaClient, LlmClient, LlmConfigError, client_for_tier, model_for
from .musr import CaseSkeleton, SuspectSkeleton, load_skeletons
from .rules import PLAYERS_MAX, PLAYERS_MIN, SHOP_WORDS, check_case
from .schema import (
    THEME_KO,
    CaseClue,
    CaseJson,
    CaseMeta,
    CaseSuspect,
    LlmCaseText,
    Place,
    Solution,
    TimelineEvent,
)

DEFAULT_SKELETONS = Path(__file__).resolve().parent.parent / "data" / "musr_skeletons.jsonl"
MAX_ATTEMPTS = 5
SOLVER_RUNS = 3

ClueKind = Literal["means", "motive", "opportunity", "suspicious", "clearing"]


class GenerationFailed(Exception):
    def __init__(self, message: str, attempts: list[dict]):
        super().__init__(message)
        self.attempts = attempts


@dataclass
class SuspectPlan:
    key: str  # A/B/C (Llama 에게 보여주는 키)
    id: str  # s1/s2/s3 (게임 id)
    sk: SuspectSkeleton
    source: str


@dataclass
class CluePlan:
    id: str
    place_id: str
    owner_key: str
    kind: ClueKind
    source_facts: list[str]
    reasoning: str | None
    is_key: bool = False
    contradicts: str | None = None
    requires: list[str] = field(default_factory=list)


@dataclass
class Plan:
    skeleton: CaseSkeleton
    theme: str
    difficulty: int
    players: int
    duration_min: int
    places: list[Place]
    crime_place_id: str
    suspects: list[SuspectPlan]
    clues: list[CluePlan]

    @property
    def culprit(self) -> SuspectPlan:
        return next(s for s in self.suspects if s.sk.is_culprit)

    def by_key(self, key: str) -> SuspectPlan:
        return next(s for s in self.suspects if s.key == key)


# ── 3단계 앞부분: 코드로 정하는 추리 구조 ─────────────────────────


def _is_shop(p: Place) -> bool:
    return any(w in p.category or w in p.name for w in SHOP_WORDS)


def build_plan(
    skeletons: list[CaseSkeleton],
    places: list[Place],
    themes: list[str],
    difficulty: int,
    players: int,
    duration_min: int,
    rng: random.Random,
) -> Plan:
    if not 4 <= len(places) <= 6:
        raise ValueError("단서 장소는 4~6곳이어야 합니다")
    if not themes:
        raise ValueError("테마를 하나 이상 골라야 합니다")
    theme = rng.choice(themes)
    sk = rng.choice(skeletons)

    # 용의자 수 = 인원 수(4~7). 원본 이야기의 범인·무고 + 다른 이야기들의 무고한 용의자로 채움
    if not PLAYERS_MIN <= players <= PLAYERS_MAX:
        raise ValueError(f"인원은 {PLAYERS_MIN}~{PLAYERS_MAX}명이어야 합니다")
    others = rng.sample([x for x in skeletons if x.id != sk.id], players - 2)
    picked = [(sk.culprit, sk.id), (sk.innocents[0], sk.id)] + [(o.innocents[0], o.id) for o in others]
    ids = [f"s{i}" for i in range(1, players + 1)]
    rng.shuffle(ids)  # 범인이 늘 s1 이 되지 않게
    suspects = [SuspectPlan(key=k, id=i, sk=s, source=src) for k, i, (s, src) in zip("ABCDEFG", ids, picked)]
    culprit, inn1, inn2, *more = suspects

    # 범행 장소: 가게가 아닌 곳(상점 보호). 동선 후반에 오도록 뒤에서부터 찾음
    crime = next((p for p in reversed(places) if not _is_shop(p)), None)
    if crime is None:
        raise ValueError("가게가 아닌 장소(공원·정자·정류장 등)가 최소 1곳 필요합니다")

    def facts(s: SuspectPlan, kind: str) -> tuple[list[str], str | None]:
        pil = s.sk.pillar(kind)  # type: ignore[arg-type]
        if pil is None:
            return [], None
        f = rng.choice(pil.facts)
        return f.evidence, f.reasoning

    missing = next(k for k in ("means", "motive", "opportunity") if not getattr(inn1.sk, k))
    items: list[tuple[SuspectPlan, ClueKind]] = [
        (inn1, "suspicious"),
        (culprit, "opportunity"),
        (culprit, "means"),
        (inn2, "suspicious"),
        (culprit, "motive"),
        (inn1, "clearing"),
        *[(s, "suspicious") for s in more],  # 장소가 남으면 추가 용의자의 헛다리 단서
    ][: len(places)]

    # 범행 장소에는 범인의 '수단' 단서를 둠(현장에 남은 흔적)
    order = [p for p in places if p.place_id != crime.place_id]
    means_idx = next(i for i, (_, k) in enumerate(items) if k == "means")
    slots: list[Place] = []
    rest = iter(order)
    for i in range(len(items)):
        slots.append(crime if i == means_idx else next(rest))

    clues: list[CluePlan] = []
    for n, ((s, kind), place) in enumerate(zip(items, slots), start=1):
        if kind == "clearing":
            src = [f"{s.sk.name_en} could NOT have a {missing}. Write a fact that rules this out (e.g. verified alibi, no access, no reason)."]
            why = None
        else:
            src, why = facts(s, kind)
        clues.append(
            CluePlan(
                id=f"c{n}",
                place_id=place.place_id,
                owner_key=s.key,
                kind=kind,
                source_facts=src,
                reasoning=why,
                is_key=s is culprit and kind in ("opportunity", "means"),
                contradicts=f"{s.id}.alibi" if s is culprit and kind == "opportunity" else None,
            )
        )
    # 방문 순서대로 열리도록: 앞 장소의 단서가 열려야 다음 단서가 열림
    by_place = {c.place_id: c for c in clues}
    prev: CluePlan | None = None
    for p in places:
        c = by_place.get(p.place_id)
        if c is None:
            continue
        if prev:
            c.requires = [prev.id]
        prev = c
    return Plan(sk, theme, difficulty, players, duration_min, places, crime.place_id, suspects, clues)


# ── 3·6단계: Llama 각색 ─────────────────────────────────────────

SYSTEM = """너는 한국 동네를 배경으로 한 걷기 추리 게임의 사건 작가다.
영어 추리 뼈대(MuSR)를 받아 같은 논리 구조를 유지한 채 한국어 동네 사건으로 각색한다.

반드시 지킬 것
1. 누가 범인인지, 각 용의자의 수단·동기·기회 유무, 단서마다 누구에 관한 어떤 종류의 사실인지 바꾸지 않는다.
2. 원작의 살인·흉기를 고른 테마에 맞게 바꾼다(도난이면 훔친 물건과 훔친 방법, 실종이면 데려간 방법 등). 살인 테마가 아니면 폭력 묘사를 하지 않는다.
3. 장소는 주어진 장소 이름과 종류에 맞는 일만 일어나게 한다. 가게 안으로 들어가야 하는 단서는 쓰지 않는다(간판·외부 게시물·직원 증언은 가능).
4. 단서 문장은 사실만 담고 '범인은 ~'처럼 정답을 말하지 않는다. 범인의 기회 단서는 범인이 말한 알리바이와 부딪혀야 하지만,
   단서 하나만으로 알리바이가 바로 깨지면 안 된다. 시각 단서와 장소 단서처럼 두 단서를 합쳐야 모순이 드러나게 쓴다.
   무고한 용의자 중 최소 1명도 같은 시간대에 범행 장소 근처에 있었던 정황을 준다(그 사람의 수단·동기·기회 유무는 바꾸지 않음).
5. 시각은 HH:MM, 사건 시간대 안에서 앞뒤가 맞게. 같은 사람이 먼 장소를 너무 빨리 오가지 않게.
6. 이름은 한국 이름 3글자, 서로 다르게. 주어진 용의자 전원(key A~G)을 빠짐없이 쓰고, key와 단서 id는 주어진 그대로 쓴다. 단서가 없는 용의자도 지식 카드와 알리바이는 채운다.
7. 타임라인에는 범인이 범행 시간대에 범행 장소에서 범행하는 사건을 반드시 넣는다.
"""

KIND_KO = {"means": "수단", "motive": "동기", "opportunity": "기회", "suspicious": "수상한 점(무고함, 헛다리 단서)", "clearing": "혐의를 벗기는 사실"}


def build_prompt(plan: Plan, feedback: list[str]) -> str:
    sk = plan.skeleton
    data = {
        "theme": f"{plan.theme} ({THEME_KO[plan.theme]})",
        "difficulty": {1: "쉬움: 단서를 분명하게", 2: "보통", 3: "어려움: 단서를 간접적으로, 헛다리를 그럴듯하게"}[plan.difficulty],
        "players": plan.players,
        "duration_min": plan.duration_min,
        "original": {"victim": sk.victim, "crime_scene": sk.crime_scene, "weapon": sk.weapon},
        "crime_place_id": plan.crime_place_id,
        "places": [{"place_id": p.place_id, "name": p.name, "category": p.category} for p in plan.places],
        "suspects": [
            {
                "key": s.key,
                "is_culprit": s.sk.is_culprit,
                "original_role": s.sk.role,
                "motive_type": s.sk.motive_type,
                "original_alibi": s.sk.alibi,
                "has_means": s.sk.means,
                "has_motive": s.sk.motive,
                "has_opportunity": s.sk.opportunity,
                "pillars": [{"kind": p.kind, "facts": [f.claim for f in p.facts]} for p in s.sk.pillars],
            }
            for s in plan.suspects
        ],
        "clues": [
            {
                "id": c.id,
                "place_id": c.place_id,
                "about_suspect": c.owner_key,
                "kind": KIND_KO[c.kind],
                "source_facts": c.source_facts,
                "why_it_matters": c.reasoning,
                "must_contradict_alibi_of": c.owner_key if c.contradicts else None,
            }
            for c in plan.clues
        ],
    }
    msg = "아래 뼈대로 사건을 각색해 JSON 으로 출력해.\n\n" + json.dumps(data, ensure_ascii=False, indent=1)
    msg += "\n\n" + output_rules(plan)
    if feedback:
        msg += "\n\n이전 출력의 문제를 모두 고쳐서 다시 써:\n- " + "\n- ".join(feedback)
    return msg


def output_rules(plan: Plan) -> str:
    """작은 모델이 자주 틀리는 형식을 예시로 못박음(키 누락, 날짜 붙은 시각, 장소 이름을 이름·역할에 넣기, 정답 노출)."""
    keys = [s.key for s in plan.suspects]
    clue_ids = [c.id for c in plan.clues]
    culprit_key = plan.culprit.key
    return "\n".join(
        [
            "출력 규칙(꼭 지킬 것)",
            f"- timeline 에 범인(key {culprit_key})이 범행 장소 {plan.crime_place_id} 에서 범행하는 사건을 반드시 하나 넣는다. "
            f"actor_key 는 \"{culprit_key}\", place_id 는 \"{plan.crime_place_id}\", time 은 time_window 의 start~end 사이.",
            f"- suspects 에는 {len(keys)}명 전원을 key {', '.join(keys)} 로 하나씩, 빠짐없이 넣는다.",
            f"- clues 에는 단서 {', '.join(clue_ids)} 를 하나씩, 빠짐없이 넣는다.",
            '- time_window 는 날짜 없이 시:분만. 예: {"start": "14:00", "end": "15:30"}. timeline 의 time 도 "14:20" 처럼.',
            "- name 은 성+이름 3글자의 한국 사람 이름(형식: [성][이름 두 글자]). 5명 모두 새로 지어 서로 다르게. 장소 이름이나 직책을 이름에 넣지 않는다.",
            "- role 은 직업·관계(형식: [동네 장소] [직업]), alibi·secret 은 완결된 한 문장, first_line 은 본인이 하는 존댓말 대사 한 문장(범행을 인정하지 않음).",
            "- 단서는 장소에서 관찰한 사실 한 문장. 형식: \"[장소의 물건·사람]에 따르면/에 [시각]쯤 [인물]이 [행동]했다.\" "
            "정답을 말하는 문장(\"범인은 [인물]이다\", \"[인물]은 수단과 기회가 있다\")은 쓰지 않는다.",
            "- 단서는 정황만 보여 주고 결론은 플레이어가 내리게 한다. 누가 훔쳤다·범행했다처럼 범행 자체를 단서에 쓰지 않는다.",
            "- 단서 문장에 수단·동기·기회·헛다리·무고 같은 단서 종류 표시를 붙이지 않는다.",
            "- 문장은 짧고 자연스러운 한국어로, 단서마다 내용이 서로 달라야 한다. 모든 단서를 같은 문장 틀로 시작하지 않는다.",
            "- 위 형식의 대괄호 부분은 이 사건에 맞게 새로 채운다. 예시 문구를 그대로 베끼지 않는다.",
        ]
    )


def short_errors(e: Exception, limit: int = 5) -> list[str]:
    """재설계 프롬프트에 넣을 짧은 오류 목록. pydantic 오류는 위치·이유·입력값만."""
    if isinstance(e, ValidationError):
        out = []
        for err in e.errors()[:limit]:
            loc = ".".join(str(x) for x in err["loc"])
            got = str(err.get("input", ""))[:40]
            out.append(f"형식 오류: {loc} — {err['msg']} (받은 값: {got})")
        return out
    if isinstance(e, json.JSONDecodeError):
        return ["형식 오류: 출력 JSON 이 중간에 끊김. 같은 문장을 반복하지 말고, knowledge 는 3~6개 짧은 문장으로."]
    return [f"형식 오류: {str(e)[:200]}"]


def assemble(plan: Plan, text: LlmCaseText, model: str, tier: str = "free") -> CaseJson:
    by_key = {s.key: s for s in text.suspects}
    missing = [s.key for s in plan.suspects if s.key not in by_key]
    if missing:
        raise ValueError(f"용의자 {missing} 가 출력에 없음")
    clue_text = {c.id: c.text for c in text.clues}
    missing_c = [c.id for c in plan.clues if c.id not in clue_text]
    if missing_c:
        raise ValueError(f"단서 {missing_c} 가 출력에 없음")
    key_to_id = {s.key: s.id for s in plan.suspects}

    suspects = sorted(
        (
            CaseSuspect(
                id=s.id,
                name=by_key[s.key].name,
                role=by_key[s.key].role,
                means=s.sk.means,  # 구조는 MuSR 뼈대 값을 그대로(LLM 이 바꿀 수 없음)
                motive=s.sk.motive,
                opportunity=s.sk.opportunity,
                alibi=by_key[s.key].alibi,
                secret=by_key[s.key].secret,
                first_line=by_key[s.key].first_line,
                knowledge_card=by_key[s.key].knowledge,
            )
            for s in plan.suspects
        ),
        key=lambda x: x.id,
    )
    # 시간순 정렬은 모델에 맡기지 않고 코드에서(HH:MM 은 스키마가 보장하므로 문자열 정렬 = 시간 정렬)
    timeline = [
        TimelineEvent(time=e.time, actor=key_to_id.get(e.actor_key) if e.actor_key else None, event=e.event, place_id=e.place_id)
        for e in sorted(text.timeline, key=lambda e: e.time)
    ]
    clues = [CaseClue(id=c.id, place_id=c.place_id, fact=clue_text[c.id], contradicts=c.contradicts, requires=c.requires) for c in plan.clues]
    culprit_id = plan.culprit.id
    return CaseJson(
        title=text.title,
        summary=text.summary,
        prologue=text.prologue,
        crime_place_id=plan.crime_place_id,
        time_window=text.time_window,
        culprit_id=culprit_id,
        suspects=suspects,
        timeline=timeline,
        clues=clues,
        solution=Solution(culprit_id=culprit_id, key_clues=[c.id for c in plan.clues if c.is_key]),
        explanation=text.explanation,
        meta=CaseMeta(
            tier=tier,  # type: ignore[arg-type]
            model=model,
            theme=plan.theme,  # type: ignore[arg-type]
            source="MuSR murder_mystery " + ", ".join(sorted({f"#{int(s.source.split('_')[-1])}" for s in plan.suspects})) + " (MIT)",
            difficulty=plan.difficulty,
        ),
    )


# ── 5단계: Solver ──────────────────────────────────────────────

SOLVER_SYSTEM = (
    "너는 추리 게임 플레이어다. 주어진 단서와 용의자 공개 정보만으로 범인과 결정적 근거 단서 2개를 고른다. "
    "범인은 수단·동기·기회를 모두 가진 사람이다. 단서가 사고·실수 등 범인이 없는 일임을 가리키면 culprit_id 를 \"none\" 으로 답한다."
)
SOLVER_SCHEMA = {
    "type": "object",
    "properties": {
        "reasoning": {"type": "string"},
        "culprit_id": {"type": "string"},
        "clue_ids": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
    },
    "required": ["reasoning", "culprit_id", "clue_ids"],
}


def solver_view(case: CaseJson, only_clues: list[str] | None = None) -> str:
    """플레이어가 볼 수 있는 것만: culprit_id·solution·secret·means 등은 넣지 않음."""
    pub = [{"id": s.id, "name": s.name, "role": s.role, "claimed_alibi": s.alibi} for s in case.suspects]
    clues = [{"id": c.id, "text": c.fact} for c in case.clues if only_clues is None or c.id in only_clues]
    return json.dumps({"title": case.title, "summary": case.summary, "suspects": pub, "clues": clues}, ensure_ascii=False, indent=1)


def _solve_once(llm: LlmClient, purpose: str, view: str, temperature: float) -> dict:
    """Solver 답 하나. 출력이 잘리거나 깨지면(작은 모델의 반복 출력 등) 오답으로 셈."""
    try:
        return llm.json_chat(purpose, SOLVER_SYSTEM, view, SOLVER_SCHEMA, temperature=temperature)
    except ValueError as e:  # JSONDecodeError 포함
        return {"culprit_id": None, "error": f"{type(e).__name__}: {str(e)[:120]}"}


def run_solver(llm: LlmClient, case: CaseJson) -> dict:
    answers = [_solve_once(llm, "solver", solver_view(case), 0.8) for _ in range(SOLVER_RUNS)]
    correct = sum(a.get("culprit_id") == case.culprit_id for a in answers)
    result = {"runs": SOLVER_RUNS, "correct": correct, "passed": correct >= 2, "too_easy": False, "answers": answers}
    if correct == SOLVER_RUNS:
        # '너무 쉬움' = 핵심 단서 두 개를 합치지 않아도 풀림. 핵심 단서를 하나씩 빼고(나머지 단서는 모두 보여 주고)
        # 각각 한 번씩 풀게 해서, 어느 쪽을 빼도 범인을 맞히면 너무 쉬움.
        # (예전 기준 '기회 단서 하나만 보여 주기'는 단서에 범인 이름이 있으면 늘 맞혀서 구조적으로 '너무 쉬움'이 나왔음)
        all_ids = [c.id for c in case.clues]
        keys = [k for k in case.solution.key_clues if k in all_ids]
        if keys:
            hits = []
            for k in keys:
                one = _solve_once(llm, "solver_single", solver_view(case, [c for c in all_ids if c != k]), 0.2)
                hits.append(one.get("culprit_id") == case.culprit_id)
            result["too_easy"] = all(hits)
            result["without_key"] = dict(zip(keys, hits))
    return result


# ── 전체 ───────────────────────────────────────────────────────


def inline_schema(schema: dict) -> dict:
    """$defs/$ref 를 펼친 JSON 스키마. 작은 로컬 모델 서버도 그대로 읽을 수 있게 합니다."""
    defs = schema.get("$defs", {})

    def walk(n):
        if isinstance(n, dict):
            if "$ref" in n:
                return walk(defs[n["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in n.items() if k != "$defs"}
        if isinstance(n, list):
            return [walk(x) for x in n]
        return n

    return walk(schema)


def generate_case(
    places: list[Place],
    themes: list[str],
    difficulty: int = 2,
    players: int = 4,
    duration_min: int = 40,
    llm: LlmClient | None = None,
    skeletons: list[CaseSkeleton] | None = None,
    walk_min: dict[tuple[str, str], int] | None = None,
    seed: int | None = None,
    tier: str = "free",
) -> dict:
    """tier: free = 무료 설정(Ollama qwen2.5:14b 기본), paid = OpenAI GPT-4 계열(llm.client_for_tier).
    유료 키가 없거나 설정이 잘못되면 GenerationFailed(stage "config") — 서버는 그 요청만 실패 처리."""
    if llm is None:
        try:
            llm = client_for_tier(tier)
        except LlmConfigError as e:
            raise GenerationFailed(str(e), [{"attempt": 0, "stage": "config", "errors": [str(e)]}]) from e
    skeletons = skeletons or load_skeletons(DEFAULT_SKELETONS)
    rng = random.Random(seed)
    plan = build_plan(skeletons, places, themes, difficulty, players, duration_min, rng)
    categories = {p.place_id: p.category for p in places}
    place_names = {p.place_id: p.name for p in places}
    schema = inline_schema(LlmCaseText.model_json_schema())
    feedback: list[str] = []
    attempts: list[dict] = []
    too_easy_best: tuple[CaseJson, dict] | None = None  # 끝내 쉬우면 쓸 통과안(가장 나중 것 = 피드백을 가장 많이 반영)

    def result(case: CaseJson, too_easy: bool) -> dict:
        return {
            "case": case.model_dump(),
            "attempts": attempts,
            "too_easy": too_easy,  # True 면 '너무 쉬움'을 끝내 못 고친 통과안
            "tier": tier,
            "models": {"design": model_for(llm, "design"), "solver": model_for(llm, "solver")},
            "usage": asdict(llm.usage),
        }

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            # 같은 문장을 반복하다 토큰 상한에 걸리면 JSON 이 잘려 ValueError(JSONDecodeError) → 형식 오류로 재시도
            raw = llm.json_chat("design", SYSTEM, build_prompt(plan, feedback), schema, temperature=0.8)
            text = LlmCaseText.model_validate(raw)
            case = assemble(plan, text, model_for(llm, "design"), tier=tier)
        except (ValidationError, ValueError) as e:
            feedback = short_errors(e)
            attempts.append({"attempt": attempt, "stage": "schema", "errors": feedback})
            continue
        errs = check_case(case, categories, walk_min, expected_suspects=players, place_names=place_names, target=text.target)
        if errs:
            feedback = errs
            attempts.append({"attempt": attempt, "stage": "rules", "errors": errs})
            continue
        solved = run_solver(llm, case)
        if not solved["passed"]:
            wrong = [a.get("reasoning", "")[:200] for a in solved["answers"] if a.get("culprit_id") != case.culprit_id]
            feedback = [f"정답을 모르는 플레이어가 {SOLVER_RUNS}번 중 {solved['correct']}번만 맞힘. 범인의 기회·수단 단서를 더 분명하게, 헛다리는 덜 결정적으로.", *wrong]
            attempts.append({"attempt": attempt, "stage": "solver", "errors": feedback})
            continue
        if solved["too_easy"]:
            feedback = TOO_EASY_FEEDBACK
            attempts.append({"attempt": attempt, "stage": "too_easy", "solver": {k: solved[k] for k in ("correct", "too_easy")}, "errors": feedback})
            too_easy_best = (case, solved)
            continue
        attempts.append({"attempt": attempt, "stage": "passed", "solver": {k: solved[k] for k in ("correct", "too_easy")}})
        return result(case, False)
    if too_easy_best:
        return result(too_easy_best[0], True)
    raise GenerationFailed(f"{MAX_ATTEMPTS}회 안에 규칙·Solver 검사를 통과하지 못함", attempts)


TOO_EASY_FEEDBACK = [
    "너무 쉬움: 범인의 핵심 단서 두 개 중 어느 하나를 빼도 나머지 단서만으로 범인이 드러남. 두 핵심 단서를 합쳐야만 결론이 나야 함.",
    "범인의 알리바이를 한 단서로 바로 깨지 말 것. 알리바이 반박은 두 단서를 합쳐야 드러나게 쓸 것"
    "(예: 한 단서는 '몇 시쯤 누군가 정자 쪽으로 갔다'는 시각, 다른 단서는 그 사람이 누구인지 알 수 있는 장소·물건 단서).",
    "무고한 용의자 중 최소 1명에게도 같은 시간대에 범행 장소 근처에 있었던 정황을 줄 것. 단, 무고한 사람의 수단·동기·기회 유무는 바꾸지 말 것.",
]


def plan_summary(plan: Plan) -> dict:
    return {
        "skeleton": plan.skeleton.id,
        "theme": plan.theme,
        "crime_place_id": plan.crime_place_id,
        "suspects": [
            {"key": s.key, "id": s.id, "from": s.source, "culprit": s.sk.is_culprit, "means": s.sk.means, "motive": s.sk.motive, "opportunity": s.sk.opportunity}
            for s in plan.suspects
        ],
        "clues": [
            {"id": c.id, "place_id": c.place_id, "about": c.owner_key, "kind": c.kind, "key": c.is_key, "contradicts": c.contradicts, "requires": c.requires, "source": c.source_facts}
            for c in plan.clues
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="무료 모델(Llama + MuSR) 사건 생성")
    ap.add_argument("--places", required=True, type=Path, help="장소 목록 JSON (1·2단계 출력)")
    ap.add_argument("--themes", default="theft", help="쉼표로 구분: theft,missing,fraud,threat,vandalism,murder")
    ap.add_argument("--difficulty", type=int, default=2)
    ap.add_argument("--players", type=int, default=4, help="4~7, 용의자 수와 같음")
    ap.add_argument("--duration", type=int, default=40)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--skeletons", type=Path, default=DEFAULT_SKELETONS)
    ap.add_argument("--plan-only", action="store_true", help="LLM 을 부르지 않고 MuSR 에서 뽑은 추리 구조만 출력")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--tier", choices=["free", "paid"], default="free", help="free=Ollama(qwen2.5:14b), paid=OpenAI(gpt-4.1, OPENAI_API_KEY 필요)")
    a = ap.parse_args()

    places = [Place.model_validate(p) for p in json.loads(a.places.read_text(encoding="utf-8"))]
    themes = [t.strip() for t in a.themes.split(",") if t.strip()]
    skeletons = load_skeletons(a.skeletons)
    if a.plan_only:
        plan = build_plan(skeletons, places, themes, a.difficulty, a.players, a.duration, random.Random(a.seed))
        out = {"plan": plan_summary(plan), "prompt": build_prompt(plan, [])}
    else:
        try:
            out = generate_case(places, themes, a.difficulty, a.players, a.duration, skeletons=skeletons, seed=a.seed, tier=a.tier)
        except GenerationFailed as e:
            raise SystemExit(f"사건 생성 실패: {e}")
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
        print(f"저장: {a.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
