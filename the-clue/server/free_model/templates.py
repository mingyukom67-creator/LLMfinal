"""사건 틀(case_templates.json)로 사건 만들기: 6테마 × 10단계(숫자가 클수록 어려움).

사건 틀이 정하는 것(바꾸지 않음): 범인(또는 범인 없음)·동기·방법, 다른 용의자마다 수상한 이유와 무고한 근거,
핵심 단서(추리 순서), 함정 단서, 거짓 알리바이, 반전. 용의자 수 = 단계별 수(인원 수와 무관),
단서 수 = 핵심 + max(함정, 단계별 헛다리 수), 단서마다 실제 장소 1곳.
숫자가 클수록 어려움: 용의자·함정·거짓 알리바이가 늘고, 질문 수는 줄고, 단서 문장은 간접적으로(levels 표).
LLM 은 한국 이름·대사와, 단서를 실제 카카오 장소에 맞춘 문장만 씁니다. 규칙 검사·Solver·재설계 루프는 MuSR 방식과 같습니다.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError

from .generate import (
    MAX_ATTEMPTS,
    SOLVER_RUNS,
    TOO_EASY_FEEDBACK,
    GenerationFailed,
    _is_shop,
    inline_schema,
    run_solver,
    short_errors,
)
from .llm import LlamaClient, LlmClient, model_for
from .rules import NO_CULPRIT, check_case
from .schema import CaseClue, CaseJson, CaseMeta, CaseSuspect, LlmCaseText, Place, Solution, TimelineEvent

TEMPLATES_PATH = Path(__file__).resolve().parent.parent / "data" / "case_templates.json"
KEYS = "ABCDEFGH"
TIME_WORDS = ("시간", "시각", "목격", "CCTV", "기록", "영수증", "출입", "로그", "알리바이", "시 ", "분")


@lru_cache(maxsize=4)
def load_templates(path: str | None = None) -> dict:
    return json.loads(Path(path or TEMPLATES_PATH).read_text(encoding="utf-8"))


def theme_cases(theme: str, data: dict | None = None) -> list[dict]:
    data = data or load_templates()
    th = next((t for t in data["themes"] if t["id"] == theme), None)
    if th is None:
        raise ValueError(f"사건 틀에 없는 테마: {theme}")
    return th["cases"]


def pick_template(theme: str, case_no: int, rng: random.Random, data: dict | None = None) -> dict:
    """case_no 1~10 = 그 단계 사건, 0 = 그 테마에서 무작위."""
    cases = theme_cases(theme, data)
    if case_no:
        t = next((c for c in cases if c["level"] == case_no), None)
        if t is None:
            raise ValueError(f"{theme} 테마에 {case_no}번 사건이 없어요")
        return t
    return rng.choice(cases)


def level_cfg(t: dict, data: dict | None = None) -> dict:
    return (data or load_templates())["levels"][str(t["level"])]


def suspect_count(t: dict, data: dict | None = None) -> int:
    return level_cfg(t, data)["suspects"]


def trap_count(t: dict, data: dict | None = None) -> int:
    return max(len(t["traps"]), level_cfg(t, data)["red_herrings"])


def key_clue_count(t: dict, data: dict | None = None) -> int:
    """단계별 핵심 단서 수(1~3단계 3개, 그 위 4개). 사건 틀의 단서 흐름보다 많을 수는 없음."""
    return min(len(t["clue_chain"]), level_cfg(t, data).get("key_clues", len(t["clue_chain"])))


def clue_count(t: dict, data: dict | None = None) -> int:
    """핵심 + max(함정, 단계별 헛다리). 단서마다 장소 1곳이 필요."""
    return key_clue_count(t, data) + trap_count(t, data)


def false_alibi_count(t: dict, data: dict | None = None) -> int:
    return max(len(t.get("false_alibis", [])), level_cfg(t, data).get("false_alibis", 0))


def question_bonus(t: dict, data: dict | None = None) -> int:
    """심문 질문 수 가감: 1단계 +4 → 10단계 -4."""
    return int(level_cfg(t, data).get("question_bonus", 0))


EASY_ACCEPT_LEVEL = 3  # 이 단계까지는 '너무 쉬움'이어도 그대로 씀(쉬운 사건이 목표)


def _pick_key_clues(chain: list[str], n: int) -> list[str]:
    """흐름의 첫 단서(현장)·마지막 단서(결정타)는 남기고, 가운데는 시각·기록 단서를 우선 남김."""
    if n >= len(chain):
        return list(chain)
    middle = list(enumerate(chain))[1:-1]
    middle.sort(key=lambda it: not any(w in it[1] for w in TIME_WORDS))
    keep = sorted(i for i, _ in middle[: max(0, n - 2)])
    return [chain[0], *(chain[i] for i in keep), chain[-1]][:n]


def difficulty_of(level: int) -> int:
    """예전 난이도(1~3)로: 1~4 → 1, 5~7 → 2, 8~10 → 3(앱 caseTemplates.difficultyFor 와 같음)."""
    return 1 if level <= 4 else 2 if level <= 7 else 3


def _role_core(s: str) -> str:
    return re.sub(r"\(.*?\)", "", s).strip()


# ── 계획 ──────────────────────────────────────────────────────────


@dataclass
class TSuspect:
    key: str
    id: str
    role: str
    is_culprit: bool
    suspicious: str
    innocent: str
    false_alibi: dict | None = None  # {"claim", "truth"}


@dataclass
class TClue:
    id: str
    place_id: str
    kind: str  # "key"(핵심) | "trap"(함정)
    content: str
    owner_key: str | None
    is_key: bool = False
    contradicts: str | None = None
    requires: list[str] = field(default_factory=list)  # 순서 없음(모든 장소가 처음부터 열림)
    note: str = ""  # 함정이 사건과 무관한 이유(해설용, 단서 문장에는 쓰지 않음)


@dataclass
class TPlan:
    template: dict
    theme: str
    places: list[Place]
    crime_place_id: str
    suspects: list[TSuspect]
    clues: list[TClue]

    @property
    def level(self) -> int:
        return self.template["level"]

    @property
    def no_culprit(self) -> bool:
        return self.template["answer_type"] == "reason"

    @property
    def culprit(self) -> TSuspect | None:
        return next((s for s in self.suspects if s.is_culprit), None)

    @property
    def culprit_id(self) -> str:
        c = self.culprit
        return c.id if c else NO_CULPRIT

    @property
    def difficulty(self) -> int:
        return difficulty_of(self.level)


def build_template_plan(t: dict, theme: str, places: list[Place], rng: random.Random, data: dict | None = None) -> TPlan:
    n_s, n_c = suspect_count(t, data), clue_count(t, data)
    if len(places) < n_c:
        raise ValueError(f"단서 장소가 {n_c}곳 필요한데 {len(places)}곳뿐이에요")
    reason = t["answer_type"] == "reason"

    people = [] if reason else [{"role": _role_core(t["culprit"]["role"]), "suspicious": t["culprit"]["motive"], "innocent": "", "culprit": True}]
    people += [{**s, "culprit": False} for s in t["suspects"]]
    if len(people) < n_s:
        raise ValueError(f"사건 틀 {t['id']}: 용의자가 {n_s}명 필요한데 {len(people)}명")
    people = people[:n_s]
    ids = [f"s{i}" for i in range(1, n_s + 1)]
    rng.shuffle(ids)  # 범인이 늘 s1 이 되지 않게
    suspects = [
        TSuspect(key=KEYS[i], id=sid, role=p["role"], is_culprit=p["culprit"], suspicious=p.get("suspicious", ""), innocent=p.get("innocent", ""))
        for i, (sid, p) in enumerate(zip(ids, people))
    ]
    for fa in t.get("false_alibis", []):  # who 의 역할 이름으로 찾음(예: '세탁소 직원(범인)')
        who = _role_core(fa["who"])
        s = next((x for x in suspects if x.false_alibi is None and (x.role in who or who in x.role or ("범인" in fa["who"] and x.is_culprit))), None)
        if s is None:
            s = next((x for x in suspects if x.false_alibi is None), None)
        if s:
            s.false_alibi = {"claim": fa["claim"], "truth": fa["truth"]}
    innocents = [s for s in suspects if not s.is_culprit]
    # 단계별 거짓 알리바이 수를 채우려면: 무고한 용의자가 사건과 무관한 일을 숨기려 거짓말(범인으로 오해받게 함)
    for s in innocents:
        if sum(1 for x in suspects if x.false_alibi) >= false_alibi_count(t, data):
            break
        if s.false_alibi is None:
            s.false_alibi = {
                "claim": "사건 시각에 다른 곳에 있었다고 말함(그럴듯하지만 사실이 아님)",
                "truth": f"사건과 무관한 개인 사정을 숨기려 거짓말함. 무고한 근거: {s.innocent}",
            }

    keys_txt = _pick_key_clues(list(t["clue_chain"]), key_clue_count(t, data))
    traps_txt = list(t["traps"])
    i = 0
    while len(traps_txt) < trap_count(t, data):  # 단계별 헛다리 수를 채우려면 무고한 용의자의 '수상한 점'을 함정으로
        s = innocents[i % len(innocents)]
        traps_txt.append(f"{s.role}이(가) 수상해 보이는 정황: {s.suspicious}")
        i += 1

    # 사건 장소: 가게가 아닌 곳(상점 보호). 카카오 고르기에서 맨 뒤에 둠
    crime = next((p for p in reversed(places) if not _is_shop(p)), None)
    if crime is None:
        raise ValueError("가게가 아닌 장소(공원·정류장 등)가 최소 1곳 필요합니다")
    others = [p for p in places if p.place_id != crime.place_id]

    culprit = next((s for s in suspects if s.is_culprit), None)
    order: list[tuple[str, str, str | None]] = [("key", keys_txt[0], culprit.key if culprit else None)]  # 첫 핵심 단서 = 현장
    rest_keys = [("key", k, culprit.key if culprit else None) for k in keys_txt[1:]]
    rest_traps = [("trap", tx, innocents[j % len(innocents)].key if innocents else None) for j, tx in enumerate(traps_txt)]
    mixed: list[tuple[str, str, str | None]] = []
    while rest_keys or rest_traps:  # 핵심·함정을 섞어 배치
        if rest_traps:
            mixed.append(rest_traps.pop(0))
        if rest_keys:
            mixed.append(rest_keys.pop(0))
    order += mixed
    slots = [crime] + others[: len(order) - 1]
    clues = [
        TClue(
            id=f"c{n}",
            place_id=p.place_id,
            kind=k,
            # 함정의 괄호 설명(예: '(1년 전 문자)')은 답을 알려 주므로 단서 내용에서 빼고 해설용 note 로
            content=_role_core(tx) if k == "trap" else tx,
            owner_key=ow,
            note="; ".join(re.findall(r"\((.*?)\)", tx)) if k == "trap" else "",
        )
        for n, ((k, tx, ow), p) in enumerate(zip(order, slots), start=1)
    ]

    key_clues = [c for c in clues if c.kind == "key"]
    if culprit:
        contra = next((c for c in key_clues if any(w in c.content for w in TIME_WORDS)), key_clues[-1])
        contra.contradicts = f"{culprit.id}.alibi"
        second = next((c for c in reversed(key_clues) if c is not contra), contra)
        contra.is_key = second.is_key = True
    else:
        for c in key_clues[-2:]:
            c.is_key = True
    return TPlan(template=t, theme=theme, places=places, crime_place_id=crime.place_id, suspects=suspects, clues=clues)


# ── 프롬프트 ───────────────────────────────────────────────────────

T_SYSTEM = """너는 한국 동네를 배경으로 한 걷기 추리 게임의 사건 작가다.
주어진 '사건 틀'은 바꾸지 않는다: 누가 범인인지(또는 범인이 없는지), 동기·방법, 각 용의자가 수상한 이유와 무고한 근거, 핵심 단서, 함정 단서, 거짓 알리바이, 반전.

네가 할 일
1. 용의자마다 한국 이름(3글자)과 대사를 쓴다: alibi(본인이 주장하는 알리바이), secret(숨기는 진실), first_line(존댓말 첫 대사), knowledge(아는 사실 3~6개).
   - 거짓 알리바이가 있는 용의자는 alibi 에 주장(claim), secret 에 진실(truth)을 담는다.
   - 무고한 용의자는 무고한 근거와 맞는 알리바이를, 범인은 단서와 부딪히는 알리바이를 쓴다.
2. 단서마다 주어진 내용을, 플레이어가 그 '실제 장소'에서 발견하는 한두 문장으로 쓴다(장소 이름·종류에 맞게, 가게 안에 들어가야 하는 단서는 쓰지 않음).
3. 제목(사건 틀 제목을 다듬어도 됨), summary(3문장), prologue(2~3문장), timeline, explanation(진상 해설 3~4문장, 반전 포함)을 쓴다.

지킬 것
- 단서 문장은 정황만 보여 주고 결론은 플레이어가 내리게 한다. '범인은 ~', 단서 종류 표시(핵심·함정·헛다리 등)를 쓰지 않는다.
- 범인 없는 사건이면 누구도 범인으로 몰지 않고, 해설에서 진짜 이유를 밝힌다.
- 시각은 HH:MM. 장소는 주어진 실제 장소만 쓴다.
- 단서 문장의 난이도는 clue_style 을 따른다(단계가 높을수록 간접적으로).
- 함정 단서 문장에는 그것이 사건과 무관한 이유(예: '예전 일이다', '1년 전 문자다')를 절대 쓰지 않는다. 그 이유는 explanation 에서만 밝힌다.
- 단서 문장 끝에 '(장소: …)' 같은 표시를 붙이지 않는다.
- 사건 틀의 가게(문구점·세탁소 등)는 이야기 배경이다. 단서 문장에는 주어진 실제 장소만 쓰고, timeline 은 place_id 로 실제 장소를 가리킨다.
- alibi 는 용의자 본인의 말투(1인칭 존댓말)로 쓴다. 예: "그 시간엔 가게에서 손님을 받고 있었어요."
- 모든 용의자의 alibi 를 비우지 않는다(무고한 근거를 그대로 베끼지 말고, 그 사람이 직접 하는 말로).
"""


def template_output_rules(plan: TPlan) -> str:
    keys = [s.key for s in plan.suspects]
    ids = [c.id for c in plan.clues]
    if plan.no_culprit:
        crime_rule = f"- timeline 에 사건이 일어난 일(범인 없음, actor_key 는 null)을 장소 {plan.crime_place_id} 에서 time_window 안의 시각으로 반드시 넣는다."
    else:
        c = plan.culprit
        crime_rule = f"- timeline 에 범인(key {c.key})이 사건 장소 {plan.crime_place_id} 에서 범행하는 일을 time_window 안의 시각으로 반드시 넣는다(actor_key \"{c.key}\")."
    return "\n".join(
        [
            "출력 규칙(꼭 지킬 것)",
            crime_rule,
            f"- suspects 에는 {len(keys)}명 전원을 key {', '.join(keys)} 로 하나씩, 빠짐없이 넣는다. role 은 주어진 역할 그대로.",
            f"- clues 에는 단서 {', '.join(ids)} 를 하나씩, 빠짐없이 넣는다.",
            '- time_window 는 날짜 없이 시:분만. 예: {"start": "14:00", "end": "15:30"}.',
            "- name 은 성+이름 3글자의 한국 사람 이름. 모두 새로 지어 서로 다르게.",
            "- 문장은 짧고 자연스러운 한국어로, 단서마다 같은 문장 틀로 시작하지 않는다.",
        ]
    )


def build_template_prompt(plan: TPlan, feedback: list[str]) -> str:
    t = plan.template
    pname = {p.place_id: p for p in plan.places}
    data = {
        "theme": plan.theme,
        "case_title": t["title"],
        "premise": t["premise"],
        "target": t["target"],
        "answer_type": "범인 없음(사고·실수 등 이유를 맞히는 사건)" if plan.no_culprit else "범인을 맞히는 사건",
        "truth": t["culprit"],  # 범인 역할·동기·방법(범인 없음이면 진짜 원인)
        "twist": t.get("twist", ""),
        "difficulty": f"{plan.level}단계 / 10단계(숫자가 클수록 어려움)",
        "clue_style": level_cfg(t).get("style", ""),
        "crime_place_id": plan.crime_place_id,
        "places": [{"place_id": p.place_id, "name": p.name, "category": p.category} for p in plan.places],
        "suspects": [
            {
                "key": s.key,
                "role": s.role,
                "is_culprit": s.is_culprit,
                "why_suspicious": s.suspicious,
                "why_innocent": s.innocent,
                **({"false_alibi": s.false_alibi} if s.false_alibi else {}),
            }
            for s in plan.suspects
        ],
        "clues": [
            {
                "id": c.id,
                "place_id": c.place_id,
                "place_name": pname[c.place_id].name,
                "kind": "핵심 단서" if c.kind == "key" else "함정 단서(그럴듯하지만 사건과 무관)",
                "content": c.content,
                "about_suspect": c.owner_key,
                "must_contradict_alibi_of": c.owner_key if c.contradicts else None,
                **({"why_irrelevant_for_explanation_only": c.note} if c.note else {}),
            }
            for c in plan.clues
        ],
    }
    msg = "아래 사건 틀로 사건을 써서 JSON 으로 출력해.\n\n" + json.dumps(data, ensure_ascii=False, indent=1)
    msg += "\n\n" + template_output_rules(plan)
    if feedback:
        msg += "\n\n이전 출력의 문제를 모두 고쳐서 다시 써:\n- " + "\n- ".join(feedback)
    return msg


# ── 조립 ──────────────────────────────────────────────────────────


def assemble_template(plan: TPlan, text: LlmCaseText, model: str, tier: str = "free") -> CaseJson:
    by_key = {s.key: s for s in text.suspects}
    missing = [s.key for s in plan.suspects if s.key not in by_key]
    if missing:
        raise ValueError(f"용의자 {missing} 가 출력에 없음")
    pname = {p.place_id: p.name for p in plan.places}
    cplace = {c.id: c.place_id for c in plan.clues}
    clue_text = {c.id: clean_clue_text(c.text, pname.get(cplace.get(c.id, ""), "")) for c in text.clues}
    missing_c = [c.id for c in plan.clues if c.id not in clue_text]
    if missing_c:
        raise ValueError(f"단서 {missing_c} 가 출력에 없음")
    key_to_id = {s.key: s.id for s in plan.suspects}
    suspects = sorted(
        (
            CaseSuspect(
                id=s.id,
                name=by_key[s.key].name,
                role=s.role,  # 역할은 사건 틀 그대로
                means=True,
                motive=True,
                opportunity=s.is_culprit,  # 범인만 3요소, 무고는 2요소(무고한 근거 = 기회 없음)
                alibi=by_key[s.key].alibi,
                secret=by_key[s.key].secret,
                first_line=by_key[s.key].first_line,
                knowledge_card=by_key[s.key].knowledge,
            )
            for s in plan.suspects
        ),
        key=lambda x: x.id,
    )
    timeline = [
        TimelineEvent(time=e.time, actor=key_to_id.get(e.actor_key) if e.actor_key else None, event=e.event, place_id=e.place_id)
        for e in sorted(text.timeline, key=lambda e: e.time)
    ]
    clues = [CaseClue(id=c.id, place_id=c.place_id, fact=clue_text[c.id], contradicts=c.contradicts, requires=[]) for c in plan.clues]
    return CaseJson(
        title=text.title,
        summary=text.summary,
        prologue=text.prologue,
        crime_place_id=plan.crime_place_id,
        time_window=text.time_window,
        culprit_id=plan.culprit_id,
        suspects=suspects,
        timeline=timeline,
        clues=clues,
        solution=Solution(culprit_id=plan.culprit_id, key_clues=[c.id for c in plan.clues if c.is_key]),
        explanation=text.explanation,
        meta=CaseMeta(
            tier=tier,  # type: ignore[arg-type]
            model=model,
            theme=plan.theme,  # type: ignore[arg-type]
            source=f"사건 틀 {plan.template['id']} ({plan.level}단계)",
            difficulty=plan.difficulty,
        ),
    )


# ── 생성 ──────────────────────────────────────────────────────────


def story_place_words(t: dict) -> list[str]:
    """사건 틀 이야기에 나오는 낱말(제목·설정·장소 종류·진상·역할): 타임라인에서 이야기 속 가게 이름을 허용하려고."""
    parts = [t["title"], t["premise"], t.get("crime_place_type", ""), t.get("twist", ""), *t["culprit"].values(), *(s["role"] for s in t["suspects"])]
    return [p for p in parts if p]


PLACE_TAG = re.compile(r"\s*\((?:[^()]*?(?:장소|place_\d+|확인 가능|에서 발견)[^()]*)\)\s*")


def clean_clue_text(s: str, place_name: str = "") -> str:
    """모델이 단서 끝에 붙이는 '(장소: …)'·'(place_07: … 확인 가능)' 같은 꼬리표를 지움."""
    s = PLACE_TAG.sub(" ", s)
    if place_name:
        s = re.sub(r"\s*\(" + re.escape(place_name) + r"[^()]*\)\s*", " ", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def clue_text_of(text: LlmCaseText, cid: str) -> str:
    return next((c.text for c in text.clues if c.id == cid), "")


def template_summary(plan: TPlan) -> dict:
    return {
        "id": plan.template["id"],
        "level": plan.level,
        "title": plan.template["title"],
        "answer_type": plan.template["answer_type"],
        "suspects": len(plan.suspects),
        "clues": len(plan.clues),
        "key_clues": sum(c.kind == "key" for c in plan.clues),
        "traps": sum(c.kind == "trap" for c in plan.clues),
        "false_alibis": sum(1 for s in plan.suspects if s.false_alibi),
        "question_bonus": question_bonus(plan.template),
    }


def generate_template_case(
    places: list[Place],
    theme: str,
    case_no: int = 0,
    llm: LlmClient | None = None,
    walk_min: dict[tuple[str, str], int] | None = None,
    seed: int | None = None,
    tier: str = "free",
    template: dict | None = None,
) -> dict:
    llm = llm or LlamaClient()
    rng = random.Random(seed)
    t = template or pick_template(theme, case_no, rng)
    plan = build_template_plan(t, theme, places, rng)
    categories = {p.place_id: p.category for p in places}
    place_names = {p.place_id: p.name for p in places}
    schema = inline_schema(LlmCaseText.model_json_schema())
    feedback: list[str] = []
    attempts: list[dict] = []
    too_easy_best: CaseJson | None = None

    def result(case: CaseJson, too_easy: bool) -> dict:
        return {
            "case": case.model_dump(),
            "attempts": attempts,
            "too_easy": too_easy,
            "tier": tier,
            "template": template_summary(plan),
            "models": {"design": model_for(llm, "design"), "solver": model_for(llm, "solver")},
            "usage": asdict(llm.usage),
        }

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw = llm.json_chat("design", T_SYSTEM, build_template_prompt(plan, feedback), schema, temperature=0.8)
            text = LlmCaseText.model_validate(raw)
            case = assemble_template(plan, text, model_for(llm, "design"), tier=tier)
        except (ValidationError, ValueError) as e:
            feedback = short_errors(e)
            attempts.append({"attempt": attempt, "stage": "schema", "errors": feedback})
            continue
        errs = check_case(
            case,
            categories,
            walk_min,
            expected_suspects=len(plan.suspects),
            place_names=place_names,
            target=text.target,
            expected_clues=len(plan.clues),
            story_places=story_place_words(t),
        )
        fa_missing = [s.key for s in plan.suspects if s.false_alibi and not next((x for x in text.suspects if x.key == s.key and x.alibi and x.secret), None)]
        if fa_missing:
            errs.append(f"거짓 알리바이 용의자 {fa_missing} 의 알리바이(주장)·숨긴 진실이 비어 있음")
        no_alibi = [s.key for s in text.suspects if not s.alibi.strip()]
        if no_alibi:
            errs.append(f"용의자 {no_alibi} 의 alibi 가 비어 있음: 본인이 주장하는 알리바이를 한 문장으로")
        leaks = [c.id for c in plan.clues if c.note and any(w and w in clue_text_of(text, c.id) for w in re.split(r"[;,·]\s*", c.note))]
        if leaks:
            errs.append(f"함정 단서 {leaks} 문장에 무관한 이유가 드러남: 그 이유는 해설에서만 밝힐 것")
        if errs:
            feedback = errs
            attempts.append({"attempt": attempt, "stage": "rules", "errors": errs})
            continue
        solved = run_solver(llm, case)
        if not solved["passed"]:
            wrong = [a.get("reasoning", "")[:200] for a in solved["answers"] if a.get("culprit_id") != case.culprit_id]
            feedback = [f"정답을 모르는 플레이어가 {SOLVER_RUNS}번 중 {solved['correct']}번만 맞힘. 핵심 단서를 더 분명하게, 함정은 덜 결정적으로.", *wrong]
            attempts.append({"attempt": attempt, "stage": "solver", "errors": feedback})
            continue
        if solved["too_easy"] and plan.level > EASY_ACCEPT_LEVEL:
            feedback = TOO_EASY_FEEDBACK
            attempts.append({"attempt": attempt, "stage": "too_easy", "solver": {k: solved[k] for k in ("correct", "too_easy")}, "errors": feedback})
            too_easy_best = case
            continue
        attempts.append({"attempt": attempt, "stage": "passed", "solver": {k: solved[k] for k in ("correct", "too_easy")}})
        return result(case, False)
    if too_easy_best:
        return result(too_easy_best, True)
    raise GenerationFailed(f"{MAX_ATTEMPTS}회 안에 규칙·Solver 검사를 통과하지 못함", attempts)
