"""게임 API 전체 흐름(사건 틀 방식): 가짜 카카오 + 가짜 LLM 으로 생성 → 지도(자유 순서) → 인증 → 수첩 → 심문 → 지목(범인 없음 포함) → 결과.
실제 네트워크·모델은 쓰지 않습니다."""

import os

os.environ.setdefault("THE_CLUE_SKIP_ENV_FILE", "1")

import json
import random

import pytest
from fastapi.testclient import TestClient

from api import game as G
from api import kakao
from api import main as M
from api.auth import hash_password, make_token
from api.store import GameStore
from free_model.rules import NO_CULPRIT, check_case
from free_model.schema import CaseJson, Place
from free_model.templates import (
    build_template_plan,
    clue_count,
    generate_template_case,
    load_templates,
    pick_template,
    suspect_count,
    trap_count,
)

SECRET = "test-secret"
ADMIN_PW = "test-admin-pass-123"
CENTER = (37.5665, 126.9780)
CATS = ["편의점", "카페", "공공기관", "은행", "관광명소", "문화시설", "약국", "학교", "공원", "공원"]
# 사건 틀 10단계도 들어갈 만큼(최대 10곳). 맨 뒤는 가게가 아닌 곳(사건 장소)
PLACES = [
    Place(place_id=f"place_{i:02d}", name=f"테스트장소{i}", category=CATS[i - 1], lat=CENTER[0] + 0.001 * i, lng=CENTER[1] + 0.0007 * (i % 3))
    for i in range(1, 11)
]
MARK = "(범인표시)"


class FakeTemplateLlama:
    """사건 틀 프롬프트를 읽어 그럴듯한 출력을 만듦. 범인 알리바이에 표시를 넣어 가짜 Solver 가 찾게 함(범인 없으면 none)."""

    model = "fake-template"

    def __init__(self):
        from free_model.llm import Usage

        self.usage = Usage()

    def json_chat(self, purpose, system, user, schema, temperature=0.7):
        self.usage.add(purpose, 10, 10, 0.0)
        if purpose == "design":
            data, _ = json.JSONDecoder().raw_decode(user.split("\n\n", 1)[1])
            culprit = next((s["key"] for s in data["suspects"] if s["is_culprit"]), None)
            names = ["김서준", "이하은", "박도윤", "최지우", "정민재", "한소율", "오지훈", "윤채원"]
            return {
                "title": data["case_title"],
                "summary": "동네에서 사건이 일어났다. 단서를 모으자. 범인을 찾자.",
                "prologue": "늦은 오후, 동네가 술렁였다.",
                "target": "물건",
                "time_window": {"start": "14:00", "end": "15:00"},
                "suspects": [
                    {
                        "key": s["key"],
                        "name": names[i],
                        "role": s["role"],
                        "alibi": ("그 시간엔 집에 있었어요 " + (MARK if s["key"] == culprit else "")).strip(),
                        "secret": "말 못 할 사정이 있다",
                        "first_line": "저는 아무것도 몰라요.",
                        "knowledge": ["그날 비가 왔다", "가로등이 깜빡였다", "골목이 조용했다"],
                    }
                    for i, s in enumerate(data["suspects"])
                ],
                "clues": [{"id": c["id"], "text": f"{c['id']} 근처 기록: 14시 30분 무렵 누군가 지나갔다."} for c in data["clues"]],
                "timeline": [{"time": "14:30", "actor_key": culprit, "event": "사건 발생", "place_id": data["crime_place_id"]}],
                "explanation": "진상은 이렇다.",
            }
        view = json.loads(user)
        if purpose == "solver_single":  # 핵심 단서를 빼면 못 맞힘 → 너무 쉬움 아님
            return {"reasoning": "-", "culprit_id": "s99", "clue_ids": ["c1", "c2"]}
        pick = next((s["id"] for s in view["suspects"] if MARK in s["claimed_alibi"]), NO_CULPRIT)
        return {"reasoning": "테스트", "culprit_id": pick, "clue_ids": [c["id"] for c in view["clues"]][:2]}


class FakeNpc:
    model = "fake-npc"

    def json_chat(self, purpose, system, user, schema, temperature=0.7):
        changed = "증거" in user
        return {"reply": "…사실 14:30쯤 잠깐 나갔어요." if changed else "집에 있었어요.", "statement_changed": changed}


# ── 사건 틀 ──────────────────────────────────────────────────────


def test_templates_cover_6_themes_x_10_levels_and_counts():
    data = load_templates()
    assert [t["id"] for t in data["themes"]] == ["theft", "missing", "fraud", "threat", "vandalism", "murder"]
    for th in data["themes"]:
        assert [c["level"] for c in th["cases"]] == list(range(1, 11))
        for t in th["cases"]:
            plan = build_template_plan(t, th["id"], PLACES, random.Random(1))
            assert len(plan.suspects) == suspect_count(t) == data["levels"][str(t["level"])]["suspects"]
            cfg = data["levels"][str(t["level"])]
            assert len(plan.clues) == clue_count(t) == cfg["key_clues"] + trap_count(t)
            assert sum(c.kind == "key" for c in plan.clues) == cfg["key_clues"]
            assert len({c.place_id for c in plan.clues}) == len(plan.clues)  # 단서마다 장소 1곳
            assert sum(c.kind == "trap" for c in plan.clues) >= cfg["red_herrings"]
            assert sum(1 for s in plan.suspects if s.false_alibi) >= cfg["false_alibis"]
            assert plan.clues[0].content == t["clue_chain"][0] and t["clue_chain"][-1] in [c.content for c in plan.clues]
            assert sum(c.is_key for c in plan.clues) == 2
            if t["level"] >= 7:  # 7단계부터 함정 3개 이상, 거짓 알리바이 2개 이상
                assert sum(c.kind == "trap" for c in plan.clues) >= 3
                assert sum(1 for s in plan.suspects if s.false_alibi) >= 2
            if t["answer_type"] == "reason":
                assert plan.culprit_id == NO_CULPRIT and not any(c.contradicts for c in plan.clues)
            else:
                assert sum(s.is_culprit for s in plan.suspects) == 1
                assert any(c.contradicts == f"{plan.culprit_id}.alibi" and c.is_key for c in plan.clues)
            assert not plan.places[-1].category.startswith("편의점")


def test_each_draft_has_exactly_level_suspects_4_to_8():
    data = load_templates()
    for th in data["themes"]:
        for t in th["cases"]:
            people = len(t["suspects"]) + (0 if t["answer_type"] == "reason" else 1)
            assert people == data["levels"][str(t["level"])]["suspects"], t["id"]
            assert 4 <= people <= 8


def test_levels_get_harder_toward_10():
    lv = [load_templates()["levels"][str(n)] for n in range(1, 11)]
    for a, b in zip(lv, lv[1:]):
        for k in ("suspects", "key_clues", "red_herrings", "false_alibis"):
            assert b[k] >= a[k], (k, a, b)
        assert b["question_bonus"] <= a["question_bonus"]
        # 바로 앞 단계보다 최소 한 가지는 더 어려움
        assert (
            b["suspects"] + b["key_clues"] + b["red_herrings"] + b["false_alibis"] - b["question_bonus"]
            > a["suspects"] + a["key_clues"] + a["red_herrings"] + a["false_alibis"] - a["question_bonus"]
        )
    assert lv[0]["question_bonus"] > 0 > lv[-1]["question_bonus"]
    assert all(x["red_herrings"] >= 3 and x["false_alibis"] >= 2 for x in lv[6:])  # 7단계부터


def test_clean_npc_reply_cuts_chinese_and_meta():
    bad = "그 시간엔 친구랑 커피숍에서 이야기하고 있었어요. 카메라 관련 모임에는 안 去过那里了。回答中没有提到改变说法，所以statement_changed为false。"
    assert G.clean_npc_reply(bad) == "그 시간엔 친구랑 커피숍에서 이야기하고 있었어요."
    assert G.clean_npc_reply("저는 집에 있었어요. 정말이에요!") == "저는 집에 있었어요. 정말이에요!"
    assert G.clean_npc_reply("根据设定，我不知道") == ""
    assert G.clean_npc_reply('{"reply": "몰라요"}') == ""


def test_clean_clue_text_strips_place_tags():
    from free_model.templates import clean_clue_text

    assert clean_clue_text("메모가 보임. (place_01: 은행에서 확인 가능)") == "메모가 보임."
    assert clean_clue_text("기록이 있다. (장소: 시청역)") == "기록이 있다."
    assert clean_clue_text("영수증이 떨어져 있다 (덕수공원 벤치)", "덕수공원") == "영수증이 떨어져 있다"
    assert clean_clue_text("'완료'(오후) 처리됨") == "'완료'(오후) 처리됨"


def test_pick_template_case_no():
    rng = random.Random(3)
    assert pick_template("theft", 8, rng)["level"] == 8
    assert pick_template("murder", 1, rng)["id"] == "murder-01"
    assert pick_template("fraud", 0, rng)["id"].startswith("fraud-")  # 0 = 무작위
    with pytest.raises(ValueError):
        pick_template("nope", 1, rng)


@pytest.mark.parametrize("theme,level", [("theft", 1), ("theft", 8), ("missing", 1)])
def test_generate_template_case_with_fake(theme, level):
    t = pick_template(theme, level, random.Random(0))
    out = generate_template_case(PLACES, theme, llm=FakeTemplateLlama(), seed=1, template=t)
    case = CaseJson.model_validate(out["case"])
    assert out["attempts"][-1]["stage"] == "passed" and out["too_easy"] is False
    assert out["template"]["id"] == t["id"] and out["template"]["level"] == level
    assert len(case.suspects) == suspect_count(t) and len(case.clues) == clue_count(t)
    assert all(c.requires == [] for c in case.clues)  # 순서 없음
    if t["answer_type"] == "reason":
        assert case.culprit_id == NO_CULPRIT
    errs = check_case(case, {p.place_id: p.category for p in PLACES}, expected_suspects=len(case.suspects), expected_clues=len(case.clues))
    assert errs == []


# ── 게임 API ────────────────────────────────────────────────────


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("ADMIN_USERNAME", "boss")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password(ADMIN_PW))
    monkeypatch.setenv("AUTH_SECRET", SECRET)
    monkeypatch.delenv("DEV_SKIP_DISTANCE", raising=False)
    G.set_store(GameStore(tmp_path / "games.db"))
    monkeypatch.setattr(G, "SYNC", True)
    monkeypatch.setattr(G.kakao, "collect_places", lambda lat, lng, r, **kw: PLACES[-kw.get("n", 5):])

    def fake_generate(places, theme, llm=None, tier="free", template=None, **kw):
        return generate_template_case(places, theme, llm=FakeTemplateLlama(), seed=1, tier=tier, template=template)

    monkeypatch.setattr(G, "generate_template_case", fake_generate)
    monkeypatch.setattr(G, "client_for_tier", lambda tier, timeout=180: FakeNpc())
    monkeypatch.setattr(G, "npc_client", lambda: None)  # 테스트는 Gemini 를 부르지 않음
    M.limiter.fails.clear()
    c = TestClient(M.app)
    tok = c.post("/auth/login", json={"username": "boss", "password": ADMIN_PW}).json()["token"]
    return c, {"Authorization": f"Bearer {tok}"}


def req(theme="theft", case_no=8):
    return {"lat": CENTER[0], "lng": CENTER[1], "players": 4, "duration_min": 40, "radius_m": 1000, "themes": [theme], "case_no": case_no, "tier": "free"}


def test_full_game_flow_free_order(env):
    c, h = env
    assert c.post("/consents", json={"type": "location", "version": "v1"}, headers=h).status_code == 204
    gid = c.post("/games", json=req("theft", 8), headers=h).json()["game_id"]
    st = c.get(f"/games/{gid}/status", headers=h).json()
    assert st["status"] == "ready" and st["prologue"], st
    game = G.store().get(gid)
    assert game["template"]["id"] == "theft-08" and game["template"]["suspects"] == 7

    brief = c.get(f"/games/{gid}", headers=h).json()
    assert len(brief["suspects"]) == 7  # 용의자 수 = 사건 틀 단계(인원 4명과 무관)
    assert "culprit" not in json.dumps(brief) and "secret" not in json.dumps(brief)

    # 모든 장소가 처음부터 열림, 목표 = 가장 가까운 미인증 장소, target 으로 바꿀 수 있음
    m = c.get(f"/games/{gid}/map", params={"lat": CENTER[0], "lng": CENTER[1]}, headers=h).json()
    assert m["places"] and all(p["status"] == "open" and p["name"] for p in m["places"])
    places = {p.place_id: p for p in PLACES}
    nearest = min((places[p["id"]] for p in m["places"]), key=lambda p: kakao.distance_m(CENTER[0], CENTER[1], p.lat, p.lng))
    assert m["next_place"]["id"] == nearest.place_id
    far_id = m["places"][-1]["id"]
    m2 = c.get(f"/games/{gid}/map", params={"lat": CENTER[0], "lng": CENTER[1], "target": far_id}, headers=h).json()
    assert m2["next_place"]["id"] == far_id

    # 순서 잠금 없음: 아무 장소나 반경 안이면 인증
    p = places[far_id]
    ok = c.post(f"/games/{gid}/verify", json={"place_id": p.place_id, "lat": p.lat, "lng": p.lng, "text": p.name}, headers=h).json()
    assert ok["result"] == "success" and ok["clue"]["place_name"] == p.name
    far = c.post(f"/games/{gid}/verify", json={"place_id": nearest.place_id, "lat": nearest.lat + 0.01, "lng": nearest.lng}, headers=h)
    assert far.status_code == 422 and "반경" in far.json()["detail"]
    m3 = c.get(f"/games/{gid}/map", params={"lat": CENTER[0], "lng": CENTER[1], "target": far_id}, headers=h).json()
    assert m3["next_place"]["id"] != far_id  # 인증한 곳은 목표에서 빠짐

    nb = c.get(f"/games/{gid}/notebook", headers=h).json()
    assert len(nb["clues"]) == 1 and all(x["place_name"] for x in nb["locked"])  # 잠긴 단서도 장소 이름이 보임

    sid = brief["suspects"][0]["id"]
    r = c.post(f"/games/{gid}/suspects/{sid}/messages", json={"text": "이건요?", "evidence_clue_id": ok["clue"]["id"]}, headers=h).json()
    assert r["statement_changed"] is True and r["questions_left"] == 12  # 4명 15회 + 8단계 -2 = 13회, 1회 사용

    case = game["case"]
    acc = c.post(f"/games/{gid}/accusation", json={"suspect_id": case["culprit_id"], "clue_ids": case["solution"]["key_clues"]}, headers=h).json()
    assert acc["correct"] is True
    res = c.get(f"/games/{gid}/result", headers=h).json()
    assert res["solution"]["culprit_id"] == case["culprit_id"] and res["stats"]["clues_total"] == len(case["clues"])


def test_no_culprit_case_accuse_none(env):
    c, h = env
    gid = c.post("/games", json=req("missing", 1), headers=h).json()["game_id"]  # missing-01: 범인 없음(이유 맞히기)
    game = G.store().get(gid)
    assert game["status"] == "ready" and game["case"]["culprit_id"] == NO_CULPRIT
    keys = game["case"]["solution"]["key_clues"]
    wrong = c.post(f"/games/{gid}/accusation", json={"suspect_id": game["case"]["suspects"][0]["id"], "clue_ids": keys}, headers=h).json()
    assert wrong["correct"] is False
    res = c.get(f"/games/{gid}/result", headers=h).json()
    assert res["solution"]["culprit_name"] == "범인 없음" and res["solution"]["explanation"]

    gid2 = c.post("/games", json=req("missing", 1), headers=h).json()["game_id"]
    ok = c.post(f"/games/{gid2}/accusation", json={"suspect_id": NO_CULPRIT, "clue_ids": keys}, headers=h).json()
    assert ok["correct"] is True
    assert c.get(f"/games/{gid2}/result", headers=h).json()["accused"]["suspect_name"] == "범인 없음"


def test_queue_cancel_and_orphan(env, monkeypatch):
    c, h = env
    monkeypatch.setattr(G, "SYNC", False)
    started = []
    G._waiting.clear()
    monkeypatch.setattr(G, "enqueue", lambda gid: (G._waiting.append(gid), started.append(gid)))
    a = c.post("/games", json=req(), headers=h).json()["game_id"]
    b = c.post("/games", json=req(), headers=h).json()["game_id"]
    # 같은 사람이 새로 만들면 앞의 생성은 취소
    sa = c.get(f"/games/{a}/status", headers=h).json()
    assert sa["status"] == "failed" and "취소" in sa["error"]
    assert c.get(f"/games/{b}/status", headers=h).json()["status"] == "generating"
    assert c.post(f"/games/{b}/cancel", headers=h).status_code == 204
    assert c.get(f"/games/{b}/status", headers=h).json()["status"] == "failed"
    # 생성 줄에 없는 '만드는 중' 사건(서버 재시작 등)은 실패로 바뀜
    G._waiting.clear()
    o = c.post("/games", json=req(), headers=h).json()["game_id"]
    G._waiting.clear()
    so = c.get(f"/games/{o}/status", headers=h).json()
    assert so["status"] == "failed" and "다시 시작" in so["error"]


def test_games_require_admin_and_owner(env):
    c, h = env
    assert c.post("/games", json=req()).status_code == 401
    user = {"Authorization": f"Bearer {make_token('p', 'user', 'p', SECRET)}"}
    assert c.post("/games", json=req(), headers=user).status_code == 403
    gid = c.post("/games", json=req(), headers=h).json()["game_id"]
    other = {"Authorization": f"Bearer {make_token('other', 'admin', 'other', SECRET)}"}
    assert c.get(f"/games/{gid}/status", headers=other).status_code == 404
    assert c.post("/games", json={**req(), "case_no": 11}, headers=h).status_code == 422


def test_generation_failure_is_reported_not_crash(env, monkeypatch):
    c, h = env

    def no_places(lat, lng, r, **kw):
        raise kakao.PlacesUnavailable("주변에서 단서 장소를 찾지 못했어요")

    monkeypatch.setattr(G.kakao, "collect_places", no_places)
    gid = c.post("/games", json=req(), headers=h).json()["game_id"]
    st = c.get(f"/games/{gid}/status", headers=h).json()
    assert st["status"] == "failed" and "단서 장소" in st["error"]
    assert c.get("/health").json() == {"ok": True}


def test_dev_skip_distance(env, monkeypatch):
    c, h = env
    gid = c.post("/games", json=req(), headers=h).json()["game_id"]
    nxt = c.get(f"/games/{gid}/map", headers=h).json()["next_place"]
    p = next(p for p in PLACES if p.place_id == nxt["id"])
    far = {"place_id": p.place_id, "lat": p.lat + 0.02, "lng": p.lng, "text": p.name}
    assert c.post(f"/games/{gid}/verify", json=far, headers=h).status_code == 422
    monkeypatch.setenv("DEV_SKIP_DISTANCE", "1")
    assert c.post(f"/games/{gid}/verify", json=far, headers=h).json()["result"] == "success"


def test_npc_uses_gemini_first_then_falls_back(env, monkeypatch):
    import httpx

    c, h = env
    gid = c.post("/games", json=req(), headers=h).json()["game_id"]
    sid = c.get(f"/games/{gid}", headers=h).json()["suspects"][0]["id"]
    calls = []

    class Gem:
        tier = "npc"

        def json_chat(self, purpose, system, user, schema, temperature=0.7):
            calls.append("gem")
            return {"reply": "그 시간엔 가게에서 일하고 있었어요.", "statement_changed": False}

    class GemDown(Gem):
        def json_chat(self, *a, **k):
            calls.append("gem")
            raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "http://x"), response=httpx.Response(429))

    monkeypatch.setattr(G, "npc_client", lambda: Gem())
    r = c.post(f"/games/{gid}/suspects/{sid}/messages", json={"text": "어디 있었어요?"}, headers=h).json()
    assert r["reply"] == "그 시간엔 가게에서 일하고 있었어요." and calls == ["gem"]
    calls.clear()
    monkeypatch.setattr(G, "npc_client", lambda: GemDown())
    r = c.post(f"/games/{gid}/suspects/{sid}/messages", json={"text": "정말요?"}, headers=h).json()
    assert r["reply"] == "집에 있었어요." and calls == ["gem"]  # Gemini 한 번 실패 → 무료 모델이 대답


def test_npc_client_needs_key(monkeypatch):
    from free_model.llm import npc_client

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("NPC_PROVIDER", raising=False)
    assert npc_client() is None
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder")
    nc = npc_client()
    assert nc.model == "gemini-3-flash-preview" and nc.reasoning_effort == "none"
    monkeypatch.setenv("NPC_PROVIDER", "tier")
    assert npc_client() is None


def test_test_case_starts_instantly_with_relocated_places(env, monkeypatch, tmp_path):
    from api import test_cases as TC

    c, h = env
    monkeypatch.setattr(TC, "PATH", tmp_path / "test_cases.json")
    monkeypatch.setattr(TC, "_cache", None)
    # 미리 만든 사건이 없으면 404
    assert c.post("/games", json={**req("theft", 8), "test": True}, headers=h).status_code == 404

    t = pick_template("theft", 8, random.Random(0))
    old = PLACES[: clue_count(t)]
    out = generate_template_case(old, "theft", llm=FakeTemplateLlama(), seed=1, template=t)
    TC.save_all([{"theme": "theft", "level": 8, "places": [p.model_dump() for p in old], "case": out["case"], "template": out["template"]}])
    assert c.get("/test-cases", headers=h).json() == {"available": {"theft": [8]}}

    calls = []
    monkeypatch.setattr(G, "generate_template_case", lambda *a, **k: calls.append(1))
    r = c.post("/games", json={**req("theft", 7), "test": True}, headers=h).json()  # 7번은 없음 → 가장 가까운 8번
    assert r["status"] == "ready" and calls == []
    gid = r["game_id"]
    g = G.store().get(gid)
    new = PLACES[-clue_count(t):]  # 가짜 카카오가 돌려주는 '주변' 장소
    assert [p["name"] for p in g["places"]] == [p.name for p in new]
    assert [p["place_id"] for p in g["places"]] == [p.place_id for p in old]  # 단서 연결은 그대로
    text = json.dumps(g["case"], ensure_ascii=False)
    moved = [o.name for o, n in zip(old, new) if o.name != n.name and o.name not in {x.name for x in new}]
    assert all(name not in text for name in moved)
    assert g["questions_max"] == 13 and g["test_case"] == "theft-08"
    brief = c.get(f"/games/{gid}", headers=h).json()
    assert len(brief["suspects"]) == 7
    # 다른 테마를 골라도 준비된 사건이 하나라도 있으면 그걸로 시작
    r2 = c.post("/games", json={**req("murder", 3), "test": True}, headers=h).json()
    assert r2["status"] == "ready" and G.store().get(r2["game_id"])["test_case"] == "theft-08"


def test_admin_skip_photo(env):
    c, h = env
    gid = c.post("/games", json=req(), headers=h).json()["game_id"]
    nxt = c.get(f"/games/{gid}/map", headers=h).json()["next_place"]
    p = next(p for p in PLACES if p.place_id == nxt["id"])
    body = {"place_id": p.place_id, "lat": p.lat, "lng": p.lng, "skip_photo": True}
    r = c.post(f"/games/{gid}/verify", json=body, headers=h).json()
    assert r["result"] == "success" and r["method"] == "skip" and r["clue"]
    # 반경 검사는 그대로
    far = {**body, "lat": p.lat + 0.02}
    assert c.post(f"/games/{gid}/verify", json=far, headers=h).status_code == 422


# ── 카카오 장소 고르기 ───────────────────────────────────────────


def test_kakao_pick_places_n_and_crime_last():
    docs = [
        {"id": str(i), "place_name": f"장소{i}", "category_group_name": cat, "category_name": "", "x": str(126.97 + 0.003 * (i % 4)), "y": str(37.56 + 0.003 * (i // 4))}
        for i, cat in enumerate(["편의점", "카페", "공공기관", "은행", "관광명소", "문화시설", "약국", "학교", "공원", "편의점", "카페", "공원"])
    ]
    places = kakao.pick_places(docs, 37.56, 126.97, random.Random(1), n=8)
    assert len(places) == 8 and [p.place_id for p in places] == [f"place_{i:02d}" for i in range(1, 9)]
    assert not kakao.is_shop(places[-1].name, places[-1].category)
    with pytest.raises(kakao.PlacesUnavailable):
        kakao.pick_places(docs[:2], 37.56, 126.97, random.Random(1), n=5)


def test_kakao_keyword_needs_matching_category():
    assert kakao.keyword_matches("공원", {"category_name": "여행 > 공원 > 도시근린공원"})
    assert not kakao.keyword_matches("공원", {"category_name": "산업 > 제조업"})
