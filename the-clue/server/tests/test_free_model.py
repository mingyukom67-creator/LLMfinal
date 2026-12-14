"""무료 모델 파이프라인 테스트.

실제 Llama 대신 계획을 읽어 그럴듯한 한국어 JSON 을 돌려주는 가짜 LLM 을 씁니다.
MuSR 파서와 규칙 검사는 실제 데이터(data/musr_skeletons.jsonl)로 확인합니다.
"""

import json
import random
import re
from pathlib import Path

import pytest

from free_model.generate import (
    DEFAULT_SKELETONS,
    GenerationFailed,
    build_plan,
    generate_case,
    solver_view,
)
from free_model.llm import Usage
from free_model.musr import is_usable, load_skeletons
from free_model.rules import check_case
from free_model.schema import CaseJson, Place

ROOT = Path(__file__).resolve().parent.parent
PLACES = [Place.model_validate(p) for p in json.loads((ROOT / "examples" / "places.json").read_text(encoding="utf-8"))]
SKELETONS = load_skeletons(DEFAULT_SKELETONS)
NAMES = {"A": "이서연", "B": "김태호", "C": "최민석", "D": "박지훈", "E": "한유진", "F": "오성민", "G": "정미란"}


class FakeLlama:
    """설계 요청에는 계획을 그대로 따르는 각색을, Solver 요청에는 정해진 답을 돌려줌."""

    model = "fake-llama"

    def __init__(self, solver_correct: int = 3, break_first: str | None = None):
        self.usage = Usage()
        self.solver_correct = solver_correct
        self.break_first = break_first
        self.design_calls = 0
        self.solver_calls = 0
        self.culprit_id: str | None = None

    def json_chat(self, purpose, system, user, schema, temperature=0.7):
        self.usage.add(purpose, 100, 100, 0.0)
        if purpose == "design":
            self.design_calls += 1
            data, _ = json.JSONDecoder().raw_decode(user.split("\n\n", 1)[1])  # 뼈대 JSON 뒤의 출력 규칙·피드백은 무시
            culprit_key = next(s["key"] for s in data["suspects"] if s["is_culprit"])
            crime = data["crime_place_id"]
            out = {
                "title": "은행나무 정자 앞 실종 사건",
                "summary": "어젯밤 동네에서 사건이 일어났다. 세 사람이 수상하다. 단서를 모아 범인을 찾자.",
                "prologue": "밤 10시, 정자 앞 가로등 아래에 빈 목줄 하나가 남아 있었다.",
                "target": "반려견 보리",
                "time_window": {"start": "21:00", "end": "22:00"},
                "suspects": [
                    {
                        "key": s["key"],
                        "name": NAMES[s["key"]],
                        "role": "동네 주민",
                        "alibi": "21시부터 집에 있었다",
                        "secret": "사실은 밖에 있었다",
                        "first_line": "저는 아무것도 몰라요.",
                        "knowledge": ["그날 밤 비가 왔다", "정자 앞 가로등이 깜빡였다", "관리실 불이 켜져 있었다"],
                    }
                    for s in data["suspects"]
                ],
                "clues": [{"id": c["id"], "text": f"{c['id']} 장소에서 찾은 기록: 21시 30분 무렵 누군가 지나갔다."} for c in data["clues"]],
                "timeline": [
                    {"time": "21:10", "actor_key": None, "event": "피해자 산책 시작", "place_id": data["places"][0]["place_id"]},
                    {"time": "21:35", "actor_key": culprit_key, "event": "범행", "place_id": crime},
                    {"time": "21:50", "actor_key": culprit_key, "event": "귀가", "place_id": data["places"][1]["place_id"]},
                ],
                "explanation": "범인은 알리바이와 달리 정자 앞에 있었다.",
            }
            # 첫 시도를 일부러 망가뜨려 재설계 루프를 확인
            if self.break_first and self.design_calls == 1:
                if self.break_first == "english":
                    out["clues"][0]["text"] = "Someone passed by at 21:30."
                elif self.break_first == "leak":
                    out["clues"][0]["text"] = "범인은 이서연이다."
                elif self.break_first == "schema":
                    del out["suspects"][0]
            return out
        # solver
        self.solver_calls += 1
        view = json.loads(user)
        ids = [s["id"] for s in view["suspects"]]
        right = self.culprit_id
        wrong = next(i for i in ids if i != right)
        pick = right if self.solver_calls <= self.solver_correct else wrong
        clues = [c["id"] for c in view["clues"]][:2] or ["c1", "c1"]
        return {"reasoning": "테스트", "culprit_id": pick, "clue_ids": clues}


def _culprit_for(seed: int, players: int = 4) -> str:
    plan = build_plan(SKELETONS, PLACES, ["theft", "missing"], 2, players, 40, random.Random(seed))
    return plan.culprit.id


def test_musr_skeletons_follow_spec_rule():
    """명세: 범인만 수단·동기·기회 3개, 무고는 2개 + 의심 1개"""
    assert len(SKELETONS) >= 200
    for sk in SKELETONS:
        ok, why = is_usable(sk)
        assert ok, (sk.id, why)


def test_plan_structure():
    plan = build_plan(SKELETONS, PLACES, ["theft"], 2, 4, 40, random.Random(1))
    assert len(plan.suspects) == 4 and sum(s.sk.is_culprit for s in plan.suspects) == 1
    assert len(plan.clues) == len(PLACES)
    assert len({c.place_id for c in plan.clues}) == len(PLACES)
    key = [c for c in plan.clues if c.is_key]
    assert len(key) == 2 and all(c.owner_key == plan.culprit.key for c in key)
    assert any(c.contradicts == f"{plan.culprit.id}.alibi" for c in key)
    # 범행 장소는 가게가 아님
    crime = next(p for p in PLACES if p.place_id == plan.crime_place_id)
    assert crime.category not in ("편의점", "카페")


@pytest.mark.parametrize("seed,players", [(1, 4), (2, 5), (3, 6), (11, 7), (42, 4)])
def test_generate_passes_rules_and_solver(seed, players):
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(seed, players)
    out = generate_case(PLACES, ["theft", "missing"], players=players, llm=llm, skeletons=SKELETONS, seed=seed)
    case = CaseJson.model_validate(out["case"])
    assert case.meta.tier == "free" and case.meta.source.startswith("MuSR")
    assert check_case(case, {p.place_id: p.category for p in PLACES}) == []
    culprit = next(s for s in case.suspects if s.id == case.culprit_id)
    assert culprit.means and culprit.motive and culprit.opportunity
    assert out["attempts"][-1]["stage"] == "passed"
    assert len(case.suspects) == players  # 용의자 수 = 인원 수
    assert sum(not (s.means and s.motive and s.opportunity) for s in case.suspects) == players - 1
    assert out["usage"]["calls"] >= 4  # 설계 1 + Solver 3(+너무 쉬움 검사)


def test_solver_view_hides_answer():
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(5)
    case = CaseJson.model_validate(generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=5)["case"])
    view = solver_view(case)
    for word in ("culprit", "solution", "secret", "means", "motive", "opportunity", "contradicts"):
        assert word not in view
    assert all(s.secret not in view for s in case.suspects)


@pytest.mark.parametrize("breaker", ["english", "leak", "schema"])
def test_redesign_after_bad_output(breaker):
    llm = FakeLlama(break_first=breaker)
    llm.culprit_id = _culprit_for(9)
    out = generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=9)
    assert len(out["attempts"]) == 2 and out["attempts"][0]["stage"] in ("rules", "schema")
    assert out["attempts"][1]["stage"] == "passed"


def test_fails_after_max_solver_misses():
    from free_model.generate import MAX_ATTEMPTS

    llm = FakeLlama(solver_correct=0)
    llm.culprit_id = _culprit_for(3)
    with pytest.raises(GenerationFailed) as e:
        generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=3)
    assert [a["stage"] for a in e.value.attempts] == ["solver"] * MAX_ATTEMPTS


def test_rules_catch_shop_as_crime_scene():
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(2)
    case = CaseJson.model_validate(generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=2)["case"])
    bad = case.model_copy(update={"crime_place_id": "place_02"})
    errs = check_case(bad, {p.place_id: p.category for p in PLACES})
    assert any("가게" in e for e in errs)


def test_rules_catch_travel_time():
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(2)
    case = CaseJson.model_validate(generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=2)["case"])
    walk = {(a.place_id, b.place_id): 30 for a in PLACES for b in PLACES}
    errs = check_case(case, {p.place_id: p.category for p in PLACES}, walk)
    assert any(re.search("이동", e) for e in errs)


def test_players_out_of_range():
    with pytest.raises(ValueError):
        build_plan(SKELETONS, PLACES, ["theft"], 2, 3, 40, random.Random(1))
    with pytest.raises(ValueError):
        build_plan(SKELETONS, PLACES, ["theft"], 2, 8, 40, random.Random(1))


def test_align_grounds_evidence_to_story_sentence():
    from free_model.musr import CaseSkeleton, Fact, Pillar, SuspectSkeleton
    from free_model.musr_align import align_case

    def sus(name, culprit):
        return SuspectSkeleton(
            name_en=name, role="", motive_type="", alibi="", red_herrings=[], is_culprit=culprit,
            means=True, motive=True, opportunity=culprit,
            pillars=[Pillar(kind="means", claim=f"{name} has a means.", facts=[Fact(claim="x", evidence=[f"{name} was seen purchasing nunchaku."])])],
        )

    sk = CaseSkeleton(id="t", source_index=0, victim="Mack", crime_scene="site", weapon="nunchaku",
                      suspects=[sus("Ana", False), sus("Mackenzie", True)])
    story = "Winston met Ana at home. She cleaned the car. Later a clerk said Mackenzie bought nunchaku last week. The weather was cold."
    facts = {f.suspect: f for f in align_case(sk, story)}
    assert facts["Mackenzie"].alignments[0].sentence == "Later a clerk said Mackenzie bought nunchaku last week."
    assert facts["Ana"].alignments[0].sentence is None  # Ana 의 구매 사실은 이야기에 없음


def test_llama_client_routes_models_by_purpose(monkeypatch):
    """LLAMA_MODEL_DESIGN / LLAMA_MODEL_SOLVER 로 목적별 모델을 고르고, 지정 없는 목적은 LLAMA_MODEL 을 씀."""
    import httpx

    from free_model.llm import LlamaClient

    monkeypatch.setenv("LLAMA_MODEL", "base-model")
    monkeypatch.setenv("LLAMA_MODEL_DESIGN", "design-model")
    monkeypatch.setenv("LLAMA_MODEL_SOLVER", "solver-model")
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"message": {"content": "{}"}, "prompt_eval_count": 1, "eval_count": 1})

    llm = LlamaClient(provider="ollama")
    llm.http = httpx.Client(transport=httpx.MockTransport(handler))
    for purpose in ("design", "solver", "solver_single", "other"):
        llm.json_chat(purpose, "s", "u", {})
    assert sent == ["design-model", "solver-model", "solver-model", "base-model"]
    assert [e["model"] for e in llm.usage.log] == sent

    monkeypatch.delenv("LLAMA_MODEL_SOLVER")
    assert LlamaClient(provider="ollama").model_for("solver") == "base-model"  # 지정 없으면 기본 모델


def test_rules_catch_clue_leaks():
    """단서 종류 표시(기회·헛다리·무고)와 인물의 범행 자체를 말하는 단서, 범행을 말하는 첫 대사는 탈락."""
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(2)
    case = CaseJson.model_validate(generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=2)["case"])
    cats = {p.place_id: p.category for p in PLACES}
    assert not any("종류 표시" in e or "범행 자체" in e or "첫 대사" in e for e in check_case(case, cats))
    name = case.suspects[0].name
    c0, c1, c2 = case.clues[0], case.clues[1], case.clues[2]
    clues = [
        c0.model_copy(update={"fact": c0.fact + " (기회)"}),
        c1.model_copy(update={"fact": "정자 옆에서 서성이는 사람이 보였다. (수상한 점: 무고함, 헛다리 단서)"}),
        c2.model_copy(update={"fact": f"{name}이 도난 물건을 들고 정자로 들어갔다."}),
        *case.clues[3:],
    ]
    s0 = case.suspects[0].model_copy(update={"first_line": "제가 시계를 훔쳤습니다."})
    errs = check_case(case.model_copy(update={"clues": clues, "suspects": [s0, *case.suspects[1:]]}), cats)
    assert any(f"단서 {c0.id}" in e and "종류 표시" in e for e in errs)
    assert any(f"단서 {c1.id}" in e and "종류 표시" in e for e in errs)
    assert any(f"단서 {c2.id}" in e and "범행 자체" in e for e in errs)
    assert any("첫 대사" in e for e in errs)
    # 성 없이 이름만 불러도 잡음(예: '김민수' → '민수')
    given = case.suspects[0].name[1:]
    c3 = case.clues[3] if len(case.clues) > 3 else case.clues[0]
    errs3 = check_case(case.model_copy(update={"clues": [c3.model_copy(update={"fact": f"{given}는 보석을 가져가는 계약서를 썼다."}) if c.id == c3.id else c for c in case.clues]}), cats)
    assert any(f"단서 {c3.id}" in e and "범행 자체" in e for e in errs3)
    # 이름 없이 현장 상황만 말하는 문장은 괜찮음
    ok = c2.model_copy(update={"fact": "정자 벤치 밑에서 도난 물품을 담았던 빈 상자가 발견됐다."})
    errs2 = check_case(case.model_copy(update={"clues": [ok if c.id == c2.id else c for c in case.clues]}), cats)
    assert not any(f"단서 {c2.id}" in e for e in errs2)


def _passing_case(seed: int = 2) -> CaseJson:
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(seed)
    return CaseJson.model_validate(generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=seed)["case"])


CATS = {p.place_id: p.category for p in PLACES}
PNAMES = {p.place_id: p.name for p in PLACES}


def test_too_easy_triggers_redesign_then_falls_back():
    """핵심 단서를 하나씩 빼도 풀리면(너무 쉬움) 재설계하고, 끝내 쉬우면 마지막 통과안을 too_easy 표시와 함께 씀."""
    from free_model.generate import MAX_ATTEMPTS

    llm = FakeLlama(solver_correct=10**6)  # Solver 가 늘 맞힘 → 기회 단서 하나로도 맞힘 → 너무 쉬움
    llm.culprit_id = _culprit_for(4)
    out = generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=4)
    assert [a["stage"] for a in out["attempts"]] == ["too_easy"] * MAX_ATTEMPTS
    assert out["too_easy"] is True
    assert "너무 쉬움" in out["attempts"][0]["errors"][0]
    # 보통 경우(핵심 단서 하나를 빼면 못 맞힘)는 too_easy False
    llm2 = FakeLlama()
    llm2.culprit_id = _culprit_for(4)
    assert generate_case(PLACES, ["theft"], llm=llm2, skeletons=SKELETONS, seed=4)["too_easy"] is False


def test_rules_catch_unknown_places():
    case = _passing_case()
    assert check_case(case, CATS, place_names=PNAMES) == []
    c0, c1 = case.clues[0], case.clues[1]
    clues = [
        c0.model_copy(update={"fact": "은행마을 은행에서 누군가 큰 돈을 찾아갔다."}),
        c1.model_copy(update={"fact": "커피숍 앞에서 낯선 사람이 서성였다."}),
        *case.clues[2:],
    ]
    s0 = case.suspects[0].model_copy(update={"role": "은행마을 법률사무소 변호사"})
    errs = check_case(case.model_copy(update={"clues": clues, "suspects": [s0, *case.suspects[1:]]}), CATS, place_names=PNAMES)
    assert any(f"단서 {c0.id}" in e and "은행" in e for e in errs)
    assert any(f"단서 {c1.id}" in e and "커피숍" in e for e in errs)
    # 역할의 직업 설명(법률사무소 변호사, 교회 집사 등)은 사건 장소가 아니라 검사하지 않음
    assert not any("역할" in e for e in errs)
    # 목록에 있는 장소(줄임말 포함)는 통과
    ok = [
        c0.model_copy(update={"fact": "정자에서 빈 상자가 발견됐다."}),
        c1.model_copy(update={"fact": "정류장 앞에서 버스를 기다리던 사람이 소리를 들었다."}),
        *case.clues[2:],
    ]
    errs2 = check_case(case.model_copy(update={"clues": ok}), CATS, place_names=PNAMES)
    assert not any("목록에 없는 장소" in e for e in errs2)


def test_rules_catch_same_clue_openings():
    case = _passing_case()
    n = len(case.clues)
    same = [c.model_copy(update={"fact": f"은행나무 정자에서 {i}번째 흔적이 보였다."}) if i <= n // 2 else c for i, c in enumerate(case.clues)]
    errs = check_case(case.model_copy(update={"clues": same}), CATS, place_names=PNAMES)
    assert any("같은 말" in e and "은행나무 정자" in e for e in errs)
    # 앞 어절이 같아도 다른 장소면 다른 첫머리로 봄
    mixed = [
        c.model_copy(update={"fact": f"{['은행나무 정자', '은행나무 버스정류장', '카페 모퉁이', '한빛마트24', '은행마을 관리사무소'][i % 5]}에서 흔적 {i}"})
        for i, c in enumerate(case.clues)
    ]
    assert not any("같은 말" in e for e in check_case(case.model_copy(update={"clues": mixed}), CATS, place_names=PNAMES))


def test_rules_catch_name_clashes():
    case = _passing_case()
    s0, s1 = case.suspects[0], case.suspects[1]
    clash = [s0.model_copy(update={"name": "김민지"}), s1.model_copy(update={"name": "최민지"}), *case.suspects[2:]]
    errs = check_case(case.model_copy(update={"suspects": clash}), CATS)
    assert any("서로 겹침" in e and "민지" in e for e in errs)
    errs2 = check_case(case, CATS, target=f"실종된 {s0.name}")
    assert any("피해자" in e and s0.name in e for e in errs2)
    assert not any("피해자" in e for e in check_case(case, CATS, target="반려견 보리"))


def test_tier_selects_client(monkeypatch):
    """free 는 무료 설정(Ollama), paid 는 OpenAI(gpt-4.1 기본, 목적별 덮어쓰기, json_schema strict). 사용량에 tier·토큰."""
    import httpx

    from free_model.llm import client_for_tier

    for k in ("LLAMA_PROVIDER", "LLAMA_MODEL", "LLAMA_MODEL_DESIGN", "LLAMA_MODEL_SOLVER", "PAID_MODEL", "PAID_MODEL_SOLVER", "PAID_BASE_URL", "PAID_LLAMA_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    free = client_for_tier("free")
    assert (free.tier, free.provider, free.model) == ("free", "ollama", "qwen2.5:14b")

    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")  # 테스트용 가짜 값(실제 호출 없음)
    monkeypatch.setenv("PAID_MODEL_DESIGN", "gpt-4o")
    paid = client_for_tier("paid")
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"ok\": true}"}}], "usage": {"prompt_tokens": 12, "completion_tokens": 3}})

    paid.http = httpx.Client(transport=httpx.MockTransport(handler))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}, "who": {"anyOf": [{"type": "string"}, {"type": "null"}]}}, "title": "X"}
    paid.json_chat("design", "s", "u", schema)
    paid.json_chat("solver", "s", "u", schema)
    (url, body), (_, body2) = sent
    assert url == "https://api.openai.com/v1/chat/completions"
    assert [body["model"], body2["model"]] == ["gpt-4o", "gpt-4.1"]
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    s = rf["json_schema"]["schema"]
    assert s["additionalProperties"] is False and s["required"] == ["ok", "who"] and "title" not in s
    assert all(e["tier"] == "paid" for e in paid.usage.log)
    assert paid.usage.prompt_tokens == 24 and paid.usage.completion_tokens == 6


def test_paid_without_key_fails_cleanly(monkeypatch):
    """키가 없으면 유료 요청은 GenerationFailed(stage config) — 예외가 서버를 죽이지 않고 그 요청만 실패."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(GenerationFailed) as e:
        generate_case(PLACES, ["theft"], skeletons=SKELETONS, seed=2, tier="paid")
    assert e.value.attempts[0]["stage"] == "config" and "OPENAI_API_KEY" in str(e.value)
    # tier 는 결과 사건의 meta 와 출력에 남음(가짜 클라이언트로)
    llm = FakeLlama()
    llm.culprit_id = _culprit_for(2)
    out = generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=2, tier="paid")
    assert out["tier"] == "paid" and out["case"]["meta"]["tier"] == "paid"


def test_paid_gemini_provider_and_schema_fallback(monkeypatch):
    """PAID_LLAMA_PROVIDER=gemini: Gemini OpenAI 호환 엔드포인트, 키는 GEMINI_API_KEY 만. json_schema 가 400 이면 json_object 로 대체."""
    import httpx

    from free_model.llm import client_for_tier

    for k in ("PAID_MODEL", "PAID_MODEL_DESIGN", "PAID_MODEL_SOLVER", "PAID_BASE_URL", "GEMINI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("PAID_LLAMA_PROVIDER", "gemini")
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")  # OpenAI 키만 있으면 Gemini 는 키 없음으로 실패해야 함
    with pytest.raises(GenerationFailed) as e:
        generate_case(PLACES, ["theft"], skeletons=SKELETONS, seed=2, tier="paid")
    assert "GEMINI_API_KEY" in str(e.value)

    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder")
    c = client_for_tier("paid")
    assert c.base_url == "https://generativelanguage.googleapis.com/v1beta/openai" and c.model == "gemini-3-flash-preview"
    assert c.structured == "json_object"  # Gemini 는 json_schema(strict)에서 응답이 멈춰서 기본이 json_object
    c.structured = "json_schema"  # 아래는 400 거부 시 대체 동작 확인
    modes = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        modes.append(body["response_format"]["type"])
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": {"message": "schema not supported"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"ok\": true}"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}})

    c.http = httpx.Client(transport=httpx.MockTransport(handler))
    assert c.json_chat("design", "s", "u", {"type": "object", "properties": {"ok": {"type": "boolean"}}}) == {"ok": True}
    c.json_chat("solver", "s", "u", {"type": "object", "properties": {"ok": {"type": "boolean"}}})
    assert modes == ["json_schema", "json_object", "json_object"]  # 한 번 거부되면 이후엔 바로 json_object
    assert c.structured_fallback and "json_object" in c.structured_fallback
    assert [e["structured"] for e in c.usage.log] == ["json_object", "json_object"]


def test_strict_schema_keeps_property_named_title():
    """strict 변환은 스키마 키워드 title/default 만 지우고, 사건의 'title' 같은 속성 이름은 지우지 않음(이 버그로 유료 생성이 전부 형식 오류였음)."""
    from free_model.generate import LlmCaseText, inline_schema
    from free_model.llm import strict_schema

    s = strict_schema(inline_schema(LlmCaseText.model_json_schema()))
    assert "title" in s["properties"] and "title" in s["required"]
    assert set(s["required"]) == set(LlmCaseText.model_fields)
    assert "title" not in s  # 스키마 자체의 title 키워드는 제거


class _RecordingLlama(FakeLlama):
    """solver_single 호출 때 Solver 가 본 단서 id 를 기록."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.single_views: list[list[str]] = []

    def json_chat(self, purpose, system, user, schema, temperature=0.7):
        if purpose == "solver_single":
            self.single_views.append([c["id"] for c in json.loads(user)["clues"]])
        return super().json_chat(purpose, system, user, schema, temperature)


@pytest.mark.parametrize("solver_correct,too_easy", [(4, False), (5, True)])
def test_too_easy_means_solvable_without_either_key_clue(solver_correct, too_easy):
    """너무 쉬움 = 핵심 단서 두 개를 각각 하나씩 빼고(나머지는 모두 보여 줌) 풀게 해서, 둘 다 맞히면 너무 쉬움.
    solver_correct=4: 정규 3회 + 첫 번째 핵심 단서 뺀 문제만 맞힘 → 쉽지 않음. 5: 둘 다 맞힘 → 너무 쉬움."""
    llm = _RecordingLlama(solver_correct=solver_correct)
    llm.culprit_id = _culprit_for(6)
    out = generate_case(PLACES, ["theft"], llm=llm, skeletons=SKELETONS, seed=6)
    case = CaseJson.model_validate(out["case"])
    keys = case.solution.key_clues
    all_ids = [c.id for c in case.clues]
    assert len(keys) == 2
    first = llm.single_views[:2]  # 첫 시도의 두 번의 확인
    assert first == [[c for c in all_ids if c != k] for k in keys]  # 핵심 단서 하나씩만 빠짐
    assert (out["attempts"][0]["stage"] == "too_easy") is too_easy


def test_parse_json_tolerates_fences_and_text():
    """무료 API 모델이 붙이는 ```json 코드 블록·앞뒤 설명을 견딤."""
    from free_model.llm import parse_json

    assert parse_json('{"a": 1}') == {"a": 1}
    assert parse_json('```json\n{"a": 1, "b": "x}"}\n```') == {"a": 1, "b": "x}"}
    assert parse_json('네, 여기 있어요:\n{"a": [1, 2]} 끝') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        parse_json("JSON 없음")


def test_free_tier_openrouter_preset(monkeypatch):
    """LLAMA_PROVIDER=openrouter 면 무료 사건도 OpenRouter(OpenAI 호환), 키는 OPENROUTER_API_KEY 에서만."""
    from free_model.llm import LlmConfigError, client_for_tier

    for k in ("LLAMA_MODEL", "LLAMA_BASE_URL", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LLAMA_PROVIDER", "openrouter")
    with pytest.raises(LlmConfigError):
        client_for_tier("free")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-placeholder")
    c = client_for_tier("free")
    assert (c.base_url, c.model, c.tier, c.structured) == ("https://openrouter.ai/api/v1", "qwen/qwen3-14b:free", "free", "json_object")
