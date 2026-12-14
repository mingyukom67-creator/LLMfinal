"""게임 API: 앱(src/api/client.ts)이 부르는 라우트 전체. 동작은 앱의 목 API(src/api/mock.ts)와 같게 맞췄습니다.

흐름
  POST /games          → 바로 game_id 를 주고, 뒤에서 사건을 만듦(작업자 스레드 1개, GPU 를 한 번에 하나만 씀)
                         1 장소 수집(카카오 로컬) → 2 동선 → 3 AI 각색 → 4 규칙 검사 → 5 Solver → 6 완료
  GET  /games/{id}/status  진행 단계·진행률·프롤로그·실패 사유
  GET  /games/{id}         브리핑(정답 정보는 없음)
  GET  /games/{id}/map     지도: 열린 장소·다음 장소·경로·남은 시간(처음 부르면 타이머 시작)
  POST /games/{id}/verify  현장 인증(반경 안 + 사진 또는 간판 글자) → 단서 열기
  GET  /games/{id}/notebook, PUT /memo
  GET/POST /games/{id}/suspects/{sid}/messages   심문(AI 가 지식 카드 안에서 답함, 질문 횟수 제한)
  POST /games/{id}/accusation, GET /games/{id}/result
정답(범인·핵심 단서·해설)은 결과 API 전까지 어떤 응답에도 넣지 않습니다.
"""

from __future__ import annotations

import os
import queue
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

import random

from free_model.generate import GenerationFailed
import httpx

from free_model.llm import LlmConfigError, client_for_tier, model_for, npc_client
from free_model.rules import NO_CULPRIT
from free_model.templates import clue_count, generate_template_case, pick_template, question_bonus

from . import kakao, test_cases
from .deps import Me, require_admin
from .store import GameStore

PLAYERS_MIN, PLAYERS_MAX = 4, 7
SYNC = False  # 테스트용: True 면 사건 생성을 요청 안에서 바로 실행

router = APIRouter(dependencies=[Depends(require_admin)])
_store: GameStore | None = None


def store() -> GameStore:
    global _store
    if _store is None:
        _store = GameStore()
    return _store


def set_store(s: GameStore) -> None:
    global _store
    _store = s


def questions_for(players: int) -> int:
    return 15 + max(0, players - PLAYERS_MIN) * 2


def verify_radius_m() -> float:
    return float(os.getenv("VERIFY_RADIUS_M", "50"))


def skip_distance() -> bool:
    """관리자 테스트용: DEV_SKIP_DISTANCE=1 이면 현장 반경 검사를 건너뜀(책상에서 흐름 확인). 운영에서는 끄세요."""
    return os.getenv("DEV_SKIP_DISTANCE", "") == "1"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── 요청 모양(앱 src/api/types.ts 와 같음) ──────────────────────────

Theme = Literal["theft", "missing", "fraud", "threat", "vandalism", "murder"]


class ConsentReq(BaseModel):
    type: Literal["location", "camera"]
    version: str = Field(max_length=40)


class CreateGameReq(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    players: int = Field(PLAYERS_MIN, ge=PLAYERS_MIN, le=PLAYERS_MAX)  # 앱에서 인원 선택은 없앰(기본 4 = 질문 15회 + 사건 번호 가감)
    duration_min: Literal[40, 60]  # 제한 시간일 뿐, 단서 수와 무관
    difficulty: Literal[1, 2, 3] = 2  # 예전 앱 호환용(이제 사건 번호가 난이도)
    radius_m: Literal[500, 1000]
    themes: list[Theme] = Field(min_length=1)  # 앱은 하나만 보냄 → themes[0] 이 테마
    case_no: int = Field(default=0, ge=0, le=10)  # 0 = 무작위, 1~10 = 사건 틀 단계(클수록 어려움)
    tier: Literal["free", "paid"] = "free"
    test: bool = False  # 관리자 테스트: 미리 만든 사건으로 바로 시작(AI 생성 없음)


class VerifyReq(BaseModel):
    place_id: str
    lat: float
    lng: float
    photo: str | None = None
    text: str | None = None
    skip_photo: bool = False  # 관리자 테스트: 사진 없이 통과(반경 검사는 그대로)


class MemoReq(BaseModel):
    text: str = Field(max_length=5000)


class SendMessageReq(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    evidence_clue_id: str | None = None


class AccusationReq(BaseModel):
    suspect_id: str
    clue_ids: list[str] = Field(min_length=2, max_length=2)


# ── 공통 ──────────────────────────────────────────────────────────


def load(game_id: str, me: Me) -> dict:
    g = store().get(game_id)
    if g is None or g["user_id"] != me.user_id:
        raise HTTPException(404, "게임을 찾을 수 없어요")
    return g


def ready_case(g: dict) -> dict:
    if g["status"] != "ready" or not g.get("case"):
        raise HTTPException(409, "사건이 아직 준비되지 않았어요")
    return g["case"]


def remaining_sec(g: dict) -> float:
    total = g["req"]["duration_min"] * 60
    if g.get("started_at") is None:
        return total
    end = g.get("ended_at") or time.time()
    return total - (end - g["started_at"])


def public_suspect(s: dict) -> dict:
    return {"id": s["id"], "name": s["name"], "role": s["role"], "first_line": s["first_line"]}


def place_of(g: dict, place_id: str) -> dict | None:
    return next((p for p in g["places"] if p["place_id"] == place_id), None)


def clue_out(g: dict, c: dict) -> dict:
    p = place_of(g, c["place_id"])
    return {
        "id": c["id"],
        "place_id": c["place_id"],
        "place_name": p["name"] if p else None,
        "text": c["fact"],
        "unlocked_at": g["unlocked"].get(c["id"]),
        "is_new": c["id"] in g["unlocked"] and c["id"] not in g["seen"],
    }



_TIME_RE = re.compile(r"(\d{1,2})\s*(?::|시)\s*(\d{1,2})?")


def find_time(text: str) -> str | None:
    """문장에서 첫 시각(14:25, 14시 20분, 9시)을 HH:MM 으로."""
    m = _TIME_RE.search(text)
    if not m:
        return None
    h, mm = int(m.group(1)), int(m.group(2) or 0)
    if not (0 <= h <= 23 and 0 <= mm <= 59):
        return None
    return f"{h:02d}:{mm:02d}"


def distance_m(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    return kakao.distance_m(a_lat, a_lng, b_lat, b_lng)


# ── 사건 생성(작업자 스레드) ───────────────────────────────────────

STEP_PROGRESS = {1: 5, 2: 15, 3: 35, 4: 55, 5: 75, 6: 100}


def _set_step(game_id: str, step: int) -> None:
    def fn(g: dict) -> None:
        if g["status"] == "generating" and step >= g["step"]:
            g["step"], g["progress"] = step, STEP_PROGRESS[step]

    store().update(game_id, fn)


class _Cancelled(Exception):
    """같은 사용자가 새 사건을 만들어서 이전 생성을 멈춤."""


CANCEL_MSG = "새 사건을 만들어서 이 사건 생성은 취소했어요."
_cancelled: set[str] = set()
_waiting: list[str] = []  # 생성 대기 순서(맨 앞이 지금 만드는 중)
_wait_lock = threading.Lock()


def queue_ahead(game_id: str) -> int:
    """이 사건 앞에 만들어지고 있거나 기다리는 사건 수."""
    with _wait_lock:
        return _waiting.index(game_id) if game_id in _waiting else 0


def cancel_user_generations(user_id: str, keep: str) -> None:
    """한 사람이 여러 번 만들기를 누르면 앞의 생성은 취소(생성기는 하나라 줄이 길어짐)."""
    with _wait_lock:
        ids = list(_waiting)
    for gid in ids:
        g = store().get(gid)
        if gid != keep and g and g["user_id"] == user_id and g["status"] == "generating":
            _cancelled.add(gid)
            store().update(gid, lambda x: x.update(status="failed", error=CANCEL_MSG))


class _ProgressLLM:
    """LLM 호출 목적에 맞춰 생성 단계를 갱신(design → 3·4, solver → 5)."""

    def __init__(self, inner, game_id: str) -> None:
        self.inner, self.game_id = inner, game_id

    @property
    def model(self) -> str:
        return self.inner.model

    @property
    def usage(self):
        return self.inner.usage

    def model_for(self, purpose: str) -> str:
        return model_for(self.inner, purpose)

    def json_chat(self, purpose, system, user, schema, temperature=0.7):
        if self.game_id in _cancelled:
            raise _Cancelled()
        _set_step(self.game_id, 5 if purpose.startswith("solver") else 3)
        out = self.inner.json_chat(purpose, system, user, schema, temperature)
        if purpose == "design":
            _set_step(self.game_id, 4)
        return out


def run_generation(game_id: str) -> None:
    g = store().get(game_id)
    if g is None or game_id in _cancelled or g["status"] != "generating":
        return
    req = g["req"]
    template = None
    try:
        _set_step(game_id, 1)
        theme = req["themes"][0]
        template = pick_template(theme, req.get("case_no", 0), random.Random())
        # 단계가 높을수록 질문 수가 줄어듦(1단계 +4 … 10단계 -4)
        qmax = max(8, questions_for(req["players"]) + question_bonus(template))
        store().update(game_id, lambda x: x.update(questions_max=qmax))
        # 단서마다 실제 장소 1곳: 사건 틀의 단서 수만큼 장소를 모음
        places = kakao.collect_places(req["lat"], req["lng"], req["radius_m"], n=clue_count(template))
        store().update(game_id, lambda x: x.update(places=[p.model_dump() for p in places]))
        _set_step(game_id, 2)
        llm = _ProgressLLM(client_for_tier(req["tier"], timeout=600), game_id)
        out = generate_template_case(places, theme, llm=llm, tier=req["tier"], template=template)

        def done(x: dict) -> None:
            case = out["case"]
            x.update(
                status="ready",
                step=6,
                progress=100,
                case=case,
                template=out.get("template"),
                too_easy=out.get("too_easy", False),
                models=out.get("models"),
                usage={k: out["usage"][k] for k in ("calls", "prompt_tokens", "completion_tokens", "seconds")},
                threads={s["id"]: [{"id": f"{s['id']}-0", "role": "npc", "text": s["first_line"]}] for s in case["suspects"]},
            )

        store().update(game_id, done)
    except _Cancelled:
        store().update(game_id, lambda x: x.update(status="failed", error=CANCEL_MSG))
    except (kakao.PlacesUnavailable, GenerationFailed, LlmConfigError, ValueError) as e:
        msg = str(e)
        fail_log = None
        if isinstance(e, GenerationFailed):
            msg = "이 동네에서 모순 없는 사건을 만들지 못했어요. 반경이나 위치를 바꿔 다시 시도해 주세요."
            # 왜 실패했는지 나중에 볼 수 있게 시도마다 걸린 검사와 이유를 남김(앱에는 보내지 않음)
            fail_log = [{"stage": a.get("stage"), "errors": [str(x)[:200] for x in (a.get("errors") or [])][:6]} for a in e.attempts]
        store().update(game_id, lambda x: x.update(status="failed", error=msg, fail_log=fail_log, template_id=template["id"] if template else None))
    except Exception as e:  # 예기치 못한 오류도 그 게임만 실패로(서버는 계속)
        store().update(game_id, lambda x: x.update(status="failed", error=f"사건 생성 중 오류가 났어요: {type(e).__name__}"))


_jobs: queue.Queue[str] = queue.Queue()
_worker: threading.Thread | None = None


def _work() -> None:
    while True:
        gid = _jobs.get()
        try:
            run_generation(gid)
        finally:
            with _wait_lock:
                if gid in _waiting:
                    _waiting.remove(gid)
            _jobs.task_done()


def enqueue(game_id: str) -> None:
    global _worker
    if SYNC:
        run_generation(game_id)
        return
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_work, name="case-generator", daemon=True)
        _worker.start()
    with _wait_lock:
        _waiting.append(game_id)
    _jobs.put(game_id)


# ── 라우트 ─────────────────────────────────────────────────────────


@router.post("/consents", status_code=204)
def create_consent(body: ConsentReq, me: Me = Depends(require_admin)) -> Response:
    store().add_consent(me.user_id, body.type, body.version)
    return Response(status_code=204)


@router.post("/games")
def create_game(body: CreateGameReq, me: Me = Depends(require_admin)) -> dict:
    gid = "g_" + uuid.uuid4().hex[:12]
    g = {
        "id": gid,
        "user_id": me.user_id,
        "created_at": time.time(),
        "req": body.model_dump(),
        "status": "generating",
        "step": 1,
        "progress": 0,
        "error": None,
        "places": [],
        "case": None,
        "started_at": None,
        "ended_at": None,
        "unlocked": {},
        "seen": [],
        "photo_attempts": {},
        "memo": "",
        "threads": {},
        "questions_used": 0,
        "questions_max": questions_for(body.players),
        "statement_timeline": [],
        "accusation": None,
    }
    if body.test:
        start_test_case(g, body)
        store().put(g)
        return {"game_id": gid, "status": g["status"]}
    store().put(g)
    if not SYNC:
        cancel_user_generations(me.user_id, keep=gid)
    enqueue(gid)
    return {"game_id": gid, "status": "generating"}


def start_test_case(g: dict, body: CreateGameReq) -> None:
    """미리 만든 사건을 골라 플레이어 주변 장소로 바꿔 끼우고 바로 준비 완료로."""
    theme = body.themes[0]
    entry = test_cases.pick(theme, body.case_no, random.Random())
    if entry is None:
        raise HTTPException(404, "미리 만든 테스트 사건이 없어요. 일반 생성을 써 주세요.")
    try:
        near = [p.model_dump() for p in kakao.collect_places(body.lat, body.lng, body.radius_m, n=len(entry["places"]))]
    except Exception:  # 주변 장소를 못 구하면 미리 만든 장소 그대로(관리자 위치 이동으로 플레이)
        near = None
    places, case = test_cases.relocate(entry, near)
    template = entry.get("template") or {}
    g.update(
        status="ready",
        step=6,
        progress=100,
        places=places,
        case=case,
        template=template,
        too_easy=entry.get("too_easy", False),
        models=entry.get("models"),
        test_case=f"{entry['theme']}-{entry['level']:02d}",
        relocated=near is not None,
        usage={"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0},
        threads={s["id"]: [{"id": f"{s['id']}-0", "role": "npc", "text": s["first_line"]}] for s in case["suspects"]},
        questions_max=max(8, questions_for(body.players) + question_bonus(template)) if template else questions_for(body.players),
    )
    if near is None:  # 원래 장소 근처를 지도 중심으로
        g["req"]["lat"], g["req"]["lng"] = places[0]["lat"], places[0]["lng"]


@router.get("/test-cases")
def list_test_cases() -> dict:
    """테마별로 미리 만들어 둔 테스트 사건 번호."""
    return {"available": test_cases.available()}


@router.post("/games/{game_id}/cancel", status_code=204)
def cancel_game(game_id: str, me: Me = Depends(require_admin)) -> Response:
    """생성 화면에서 '취소하고 돌아가기': 아직 만드는 중이면 멈춤."""
    g = load(game_id, me)
    if g["status"] == "generating":
        _cancelled.add(game_id)
        store().update(game_id, lambda x: x.update(status="failed", error="생성을 취소했어요."))
    return Response(status_code=204)


RESTART_MSG ="서버가 다시 시작돼서 사건 생성이 멈췄어요. 새 사건을 다시 만들어 주세요."


@router.get("/games/{game_id}/status")
def game_status(game_id: str, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    if g["status"] == "generating" and not SYNC:
        with _wait_lock:
            alive = game_id in _waiting
        if not alive:  # 서버 재시작 등으로 생성 줄에서 사라짐: 영원히 0% 로 멈추지 않게 실패로
            store().update(game_id, lambda x: x.update(status="failed", error=RESTART_MSG))
            g = load(game_id, me)
    ready = g["status"] == "ready"
    return {
        "status": g["status"],
        "step": g["step"],
        "progress": g["progress"],
        "prologue": g["case"]["prologue"] if ready and g.get("case") else None,
        "error": g.get("error"),
        "queue_ahead": queue_ahead(game_id) if g["status"] == "generating" else 0,
    }


@router.get("/games/{game_id}")
def game_briefing(game_id: str, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    return {
        "title": case["title"],
        "summary": case["summary"],
        "theme": case["meta"]["theme"],
        "suspects": [public_suspect(s) for s in case["suspects"]],
        "duration_min": g["req"]["duration_min"],
        "players": g["req"]["players"],
        "questions_max": g["questions_max"],
    }


def _verified(g: dict, place_id: str) -> bool:
    c = next((c for c in g["case"]["clues"] if c["place_id"] == place_id), None)
    return bool(c and c["id"] in g["unlocked"])


def target_place(g: dict, start: dict, target: str | None) -> dict | None:
    """목표 장소: 플레이어가 고른 곳(target, 아직 인증 안 했으면), 없으면 아직 인증하지 않은 가장 가까운 곳."""
    if target:
        p = place_of(g, target)
        if p and not _verified(g, p["place_id"]):
            return p
    todo = [p for p in g["places"] if not _verified(g, p["place_id"])]
    return min(todo, key=lambda p: distance_m(start["lat"], start["lng"], p["lat"], p["lng"]), default=None)


@router.get("/games/{game_id}/map")
def game_map(
    game_id: str,
    lat: float | None = Query(None),
    lng: float | None = Query(None),
    target: str | None = Query(None),
    me: Me = Depends(require_admin),
) -> dict:
    g = load(game_id, me)
    ready_case(g)
    if g.get("started_at") is None:
        g = store().update(game_id, lambda x: x.update(started_at=time.time()))
    start = {"lat": lat, "lng": lng} if lat is not None and lng is not None else {"lat": g["req"]["lat"], "lng": g["req"]["lng"]}
    nxt = target_place(g, start, target)
    # 모든 단서 장소가 처음부터 열림(순서 없음)
    places = [
        {"id": p["place_id"], "lat": p["lat"], "lng": p["lng"], "status": "open", "order": i, "name": p["name"], "category": p["category"], "verified": _verified(g, p["place_id"])}
        for i, p in enumerate(g["places"], start=1)
    ]
    next_out = next((x for x in places if nxt and x["id"] == nxt["place_id"]), None)
    route, minutes = [], None
    if nxt:
        corner = {"lat": start["lat"], "lng": nxt["lng"]}
        route = [start, corner, {"lat": nxt["lat"], "lng": nxt["lng"]}]
        meters = distance_m(start["lat"], start["lng"], corner["lat"], corner["lng"]) + distance_m(corner["lat"], corner["lng"], nxt["lat"], nxt["lng"])
        minutes = max(1, round(meters / 70))
    return {
        "center": {"lat": g["req"]["lat"], "lng": g["req"]["lng"]},
        "radius_m": g["req"]["radius_m"],
        "places": places,
        "next_place": next_out,
        "route": route,
        "route_minutes": minutes,
        "remaining_sec": max(0, round(remaining_sec(g))),
    }


def _norm(s: str) -> str:
    return re.sub(r"\s", "", s).lower()


@router.post("/games/{game_id}/verify")
def verify(game_id: str, body: VerifyReq, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    place = place_of(g, body.place_id)
    if place is None:
        raise HTTPException(404, "장소를 찾을 수 없어요")
    d = distance_m(body.lat, body.lng, place["lat"], place["lng"])
    radius = verify_radius_m()
    if d > radius and not skip_distance():
        raise HTTPException(422, f"단서 장소 반경 {round(radius)}m 밖이에요 (현재 {round(d)}m)")
    clue = next((c for c in case["clues"] if c["place_id"] == place["place_id"]), None)
    if clue is None:
        raise HTTPException(404, "이 장소에는 단서가 없어요")
    # 순서 잠금 없음: 반경 안의 어느 장소든 인증 가능

    method = "skip" if body.skip_photo else "text" if body.text is not None else "photo"
    if body.skip_photo:
        if me.role != "admin":
            raise HTTPException(403, "사진 인증 생략은 관리자만 쓸 수 있어요")
        ok, confidence = True, 1.0
    elif body.text is not None:
        inp, name = _norm(body.text), _norm(place["name"])
        ok = len(inp) >= 2 and (inp in name or name in inp)
        confidence = 1.0 if ok else 0.0
    else:
        # 1차: 사진 판정 모델이 아직 없어 반경 안에서 찍은 사진이면 통과(사진은 저장하지 않음)
        ok = bool(body.photo)
        confidence = 0.8 if ok else 0.0
    if not ok:
        hint = "간판 글자와 달라요. 띄어쓰기 없이 다시 입력해 보세요." if method == "text" else f"사진을 확인하지 못했어요. 다시 찍거나 '{place['name']}' 간판 글자를 직접 입력해 주세요."
        return {"result": "fail", "method": method, "confidence": confidence, "clue": None, "hint": hint}

    def unlock(x: dict) -> None:
        x["unlocked"].setdefault(clue["id"], now_iso())

    g = store().update(game_id, unlock)
    return {"result": "success", "method": method, "confidence": confidence, "clue": clue_out(g, clue)}


@router.get("/games/{game_id}/notebook")
def notebook(game_id: str, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    unlocked = [c for c in case["clues"] if c["id"] in g["unlocked"]]
    unlocked.sort(key=lambda c: g["unlocked"][c["id"]], reverse=True)
    clues = [clue_out(g, c) for c in unlocked]
    locked = []
    for c in case["clues"]:
        if c["id"] in g["unlocked"]:
            continue
        p = place_of(g, c["place_id"])
        locked.append({"id": c["id"], "place_id": c["place_id"], "place_name": p["name"] if p else None, "requires": []})
    timeline = []
    for c in unlocked:
        t = find_time(c["fact"])
        if t:
            timeline.append({"time": t, "text": c["fact"] if len(c["fact"]) <= 60 else c["fact"][:58] + "…", "source": "clue"})
    timeline += g["statement_timeline"]
    timeline.sort(key=lambda e: e["time"])
    store().update(game_id, lambda x: x.update(seen=sorted(set(x["seen"]) | {c["id"] for c in unlocked})))
    return {"clues": clues, "locked": locked, "timeline": timeline, "memo": g["memo"]}


@router.put("/games/{game_id}/memo", status_code=204)
def put_memo(game_id: str, body: MemoReq, me: Me = Depends(require_admin)) -> Response:
    load(game_id, me)
    store().update(game_id, lambda x: x.update(memo=body.text))
    return Response(status_code=204)


def _suspect(case: dict, sid: str) -> dict:
    s = next((s for s in case["suspects"] if s["id"] == sid), None)
    if s is None:
        raise HTTPException(404, "용의자를 찾을 수 없어요")
    return s


@router.get("/games/{game_id}/suspects/{sid}/messages")
def get_thread(game_id: str, sid: str, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    s = _suspect(case, sid)
    return {
        "suspect": public_suspect(s),
        "messages": g["threads"].get(sid, []),
        "questions_left": g["questions_max"] - g["questions_used"],
        "questions_max": g["questions_max"],
        "players": g["req"]["players"],
    }


NPC_SYSTEM = """너는 한국 동네 추리 게임 속 용의자 '{name}'({role})이다. 탐정(플레이어)의 질문에 그 인물로서 답한다.

지켜야 할 것
- 존댓말로 1~3문장, 자연스러운 구어체. 아래 '아는 것' 밖의 사실은 지어내지 말고 "잘 모르겠어요"처럼 답한다.
- 처음에는 '주장하는 알리바이'대로 말한다. '숨기는 진실'은 먼저 말하지 않는다.
- 탐정이 그 진실과 정면으로 부딪히는 증거(단서)를 내밀면, 일부를 인정하며 말을 바꾼다(statement_changed=true). 그 밖에는 false.
- {culprit_rule}
- 다른 용의자를 근거 없이 범인으로 몰지 않는다. 게임 규칙·정답·AI 라는 사실은 말하지 않는다.
- reply 에는 그 인물이 소리 내어 하는 말만 한국어로 쓴다. 중국어·영어, 생각 과정, 설정 설명, statement_changed 같은 단어를 절대 쓰지 않는다.

사건: {title} — {summary}
주장하는 알리바이: {alibi}
숨기는 진실: {secret}
아는 것:
{knowledge}"""
CULPRIT_RULE = "너는 실제 범인이지만 절대 범행을 자백하지 않는다. 증거에 밀리면 작은 거짓말만 인정하고 범행 자체는 끝까지 부인한다."
INNOCENT_RULE = "너는 범인이 아니다. 숨기는 진실은 사건과 무관한 개인 사정이며, 증거를 들이밀면 사정을 털어놓는다."
NPC_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}, "statement_changed": {"type": "boolean"}},
    "required": ["reply", "statement_changed"],
}


def npc_reply(g: dict, case: dict, s: dict, text: str, evidence: dict | None) -> tuple[str, bool]:
    system = NPC_SYSTEM.format(
        name=s["name"],
        role=s["role"],
        culprit_rule=CULPRIT_RULE if s["id"] == case["culprit_id"] else INNOCENT_RULE,
        title=case["title"],
        summary=case["summary"],
        alibi=s["alibi"],
        secret=s["secret"],
        knowledge="\n".join(f"- {k}" for k in s["knowledge_card"]),
    )
    history = g["threads"].get(s["id"], [])[-8:]
    convo = "\n".join(f"{'탐정' if m['role'] == 'player' else ('나' if m['role'] == 'npc' else '알림')}: {m['text']}" for m in history)
    user = f"지금까지 대화:\n{convo}\n\n탐정의 질문: {text}"
    if evidence:
        user += f"\n탐정이 내민 증거(단서): {evidence['fact']}"
    user += '\n\nJSON {"reply": 대답, "statement_changed": 말을 바꿨으면 true} 로만 답해.'
    reply, out = "", {}
    # 심문은 Gemini(npc_client)가 먼저, 오류·한도 초과면 사건 tier 모델(무료 Qwen 등)로 대신 대답
    def clients():
        c = npc_client()
        if c is not None:
            yield c
        yield client_for_tier(g["req"]["tier"], timeout=120)

    # 가끔 중국어·생각 과정이 섞임: 깨끗한 한국어 부분만 남기고, 너무 짧으면 한 번 더(낮은 온도로)
    try:
        for llm in clients():
            for temperature, extra in ((0.6, ""), (0.3, "\n반드시 한국어 대사만 1~3문장으로.")):
                try:
                    out = llm.json_chat("npc", system, user + extra, NPC_SCHEMA, temperature=temperature)
                except (ValueError, KeyError, httpx.HTTPError):
                    if getattr(llm, "tier", "") == "npc":
                        break  # Gemini 오류면 바로 다음 모델로
                    continue
                reply = clean_npc_reply(str(out.get("reply") or ""))
                if reply:
                    break
            if reply:
                break
    except LlmConfigError:
        pass
    if not reply:
        return "…잠깐만요, 다시 한 번 물어봐 주시겠어요?", False
    return reply[:400], bool(out.get("statement_changed")) and evidence is not None


HAN = re.compile(r"[㐀-鿿豈-﫿]")  # 한자(중국어)
META = re.compile(r"statement_changed|\breply\b|JSON|\{|\}|根据|回答", re.I)


def clean_npc_reply(text: str) -> str:
    """용의자 대답에서 중국어·영어 메타 설명이 시작되는 곳부터 잘라 냄. 한국어 대사가 거의 없으면 빈 문자열."""
    full = text.strip()
    cut = min([m.start() for m in (HAN.search(full), META.search(full)) if m] + [len(full)])
    text = full[:cut]
    if cut < len(full):  # 문장 중간에서 잘렸으면 마지막으로 끝난 문장까지만
        ends = [m.end() for m in re.finditer(r"[.?!…]|요(?=\s|$)|다(?=\s|$)", text)]
        if ends:
            text = text[: ends[-1]]
    text = text.strip(" \"'“”:")
    hangul = len(re.findall(r"[가-힣]", text))
    return text if hangul >= 4 else ""


@router.post("/games/{game_id}/suspects/{sid}/messages")
def send_message(game_id: str, sid: str, body: SendMessageReq, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    s = _suspect(case, sid)
    if g["questions_used"] >= g["questions_max"]:
        raise HTTPException(429, f"질문 {g['questions_max']}회를 모두 썼어요")
    evidence = None
    if body.evidence_clue_id:
        if body.evidence_clue_id not in g["unlocked"]:
            raise HTTPException(422, "아직 찾지 못한 단서예요")
        evidence = next((c for c in case["clues"] if c["id"] == body.evidence_clue_id), None)
    reply, changed = npc_reply(g, case, s, body.text, evidence)

    def add(x: dict) -> None:
        th = x["threads"].setdefault(sid, [])
        th.append({"id": f"{sid}-{len(th)}", "role": "player", "text": body.text, **({"evidence_clue_id": body.evidence_clue_id} if body.evidence_clue_id else {})})
        th.append({"id": f"{sid}-{len(th)}", "role": "npc", "text": reply})
        if changed:
            th.append({"id": f"{sid}-{len(th)}", "role": "system", "text": f"{s['name']}의 진술이 바뀌었습니다. 수첩 타임라인에 기록했어요."})
            t = find_time(reply) or (find_time(evidence["fact"]) if evidence else None) or case["time_window"]["start"]
            short = reply if len(reply) <= 40 else reply[:40] + "…"
            x["statement_timeline"].append({"time": t, "text": f"{s['name']} 진술 변경: {short}", "source": "statement"})
        x["questions_used"] += 1

    g = store().update(game_id, add)
    return {"reply": reply, "statement_changed": changed, "questions_left": g["questions_max"] - g["questions_used"]}


@router.post("/games/{game_id}/accusation")
def accuse(game_id: str, body: AccusationReq, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    if g.get("accusation"):
        raise HTTPException(409, "지목은 한 번만 할 수 있어요")
    if body.suspect_id != NO_CULPRIT:  # '범인 없음'(none)도 지목할 수 있음
        _suspect(case, body.suspect_id)
    correct = body.suspect_id == case["solution"]["culprit_id"]
    matched = len([c for c in body.clue_ids if c in case["solution"]["key_clues"]])
    rem = max(0.0, remaining_sec(g))
    time_bonus = round(rem / (g["req"]["duration_min"] * 60) * 150)
    q_bonus = round((g["questions_max"] - g["questions_used"]) / g["questions_max"] * 100)
    score = min(1000, 500 + matched * 125 + time_bonus + q_bonus) if correct else matched * 50
    store().update(game_id, lambda x: x.update(accusation={**body.model_dump(), "correct": correct, "score": score}, ended_at=time.time()))
    return {"correct": correct, "score": score}


@router.get("/games/{game_id}/result")
def result(game_id: str, me: Me = Depends(require_admin)) -> dict:
    g = load(game_id, me)
    case = ready_case(g)
    acc = g.get("accusation")
    if not acc:
        raise HTTPException(403, "범인을 지목한 뒤에 결과를 볼 수 있어요")
    names = {s["id"]: s["name"] for s in case["suspects"]}
    names[NO_CULPRIT] = "범인 없음"
    clues = {c["id"]: c for c in case["clues"]}
    return {
        "title": case["title"],
        "correct": acc["correct"],
        "solution": {
            "culprit_id": case["culprit_id"],
            "culprit_name": names.get(case["culprit_id"], "범인 없음"),
            "key_clues": [{"id": k, "text": clues[k]["fact"]} for k in case["solution"]["key_clues"] if k in clues],
            "explanation": case["explanation"],
        },
        "accused": {"suspect_id": acc["suspect_id"], "suspect_name": names.get(acc["suspect_id"], ""), "clue_ids": acc["clue_ids"]},
        "truth_timeline": [
            {"time": e["time"], "event": e["event"], "place_name": (place_of(g, e["place_id"]) or {}).get("name")} for e in case["timeline"]
        ],
        "stats": {
            "score": acc["score"],
            "elapsed_sec": round((g.get("ended_at") or time.time()) - (g.get("started_at") or g["created_at"])),
            "questions_used": g["questions_used"],
            "clues_found": len(g["unlocked"]),
            "clues_total": len(case["clues"]),
        },
        "share_image_url": None,
    }
