"""The Clue API 서버(FastAPI). 지금은 관리자만 이용합니다.

    cd server
    python -m api.set_admin                      # 최초 1회, 사용자가 직접(아이디·비밀번호 → .env.local)
    uvicorn api.main:app --port 8000

설정(the-clue\\.env.local 또는 환경 변수. 이미 설정된 환경 변수가 우선):
    ADMIN_USERNAME, ADMIN_PASSWORD_HASH   관리자 계정(scrypt 해시만, 원문 없음)
    AUTH_SECRET                           토큰 서명 키
    CORS_ORIGINS                          웹 주소(쉼표 구분). 기본 http://localhost:8081,http://localhost:19006
    OPENAI_API_KEY                        유료(gpt-4.1) 사건 생성
    무료 모델은 Ollama qwen2.5:14b(LLAMA_MODEL), 유료 모델 설정은 free_model/llm.py 참고

라우트
    GET  /health                공개
    POST /auth/login            {username, password} → {user_id, token, role, name}
    GET  /auth/me               → {user_id, role, name}
    POST /admin/cases           관리자 전용. {themes, players, tier, places?} → 사건 요약 + usage
그 밖의 라우트도 모두 require_admin 으로 막습니다.
"""

from __future__ import annotations

import hmac
import json
import os
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .auth import LoginLimiter, make_token, read_token, verify_password  # noqa: F401  (테스트가 M.make_token 사용)
from .deps import Me, auth_secret, current_user, require_admin  # noqa: F401

SERVER = Path(__file__).resolve().parent.parent
ENV_FILE = SERVER.parent / ".env.local"
DEFAULT_PLACES = SERVER / "examples" / "places.json"


def load_env_file(path: Path = ENV_FILE) -> None:
    """.env.local 의 서버용 값을 환경 변수로(이미 있는 값은 그대로, 앱 번들용 EXPO_PUBLIC_* 는 건너뜀). 값은 출력하지 않음."""
    if not path.exists() or os.getenv("THE_CLUE_SKIP_ENV_FILE"):  # 테스트에서는 실제 키 파일을 읽지 않음
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and not k.startswith("EXPO_PUBLIC_") and v and k not in os.environ:
            os.environ[k] = v


load_env_file()

from free_model.generate import GenerationFailed, generate_case  # noqa: E402  (.env.local 을 읽은 뒤 import)
from free_model.schema import Place  # noqa: E402

DEFAULT_CORS = "http://localhost:8081,http://localhost:19006"


def cors_origins() -> list[str]:
    """CORS_ORIGINS(쉼표 구분)에 웹 주소를 넣음. 예: https://the-clue.pages.dev,https://theclue.kr. 없으면 로컬 Expo 웹만."""
    return [o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", DEFAULT_CORS).split(",") if o.strip()]


app = FastAPI(title="The Clue API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
limiter = LoginLimiter()
_secret = auth_secret

from . import game  # noqa: E402

app.include_router(game.router)  # 게임 API(관리자 전용): /consents, /games/...


class LoginReq(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class LoginRes(BaseModel):
    user_id: str
    token: str
    role: str
    name: str


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/auth/login", response_model=LoginRes)
def login(body: LoginReq, request: Request) -> LoginRes:
    ip = request.client.host if request.client else "unknown"
    if limiter.locked(ip):
        raise HTTPException(429, "로그인 실패가 많아요. 10분 뒤에 다시 시도해 주세요")
    secret = _secret()
    admin_user = os.getenv("ADMIN_USERNAME", "")
    admin_hash = os.getenv("ADMIN_PASSWORD_HASH", "")
    # 지금은 관리자 계정 하나만 있음. 아이디 비교도 상수 시간으로
    user_ok = bool(admin_user) and secrets_equal(body.username, admin_user)
    pw_ok = bool(admin_hash) and verify_password(body.password, admin_hash)
    if not (user_ok and pw_ok):
        limiter.failed(ip)
        raise HTTPException(401, "아이디 또는 비밀번호가 맞지 않아요")
    role = "admin"  # 일반 사용자 계정이 생기면 여기서 role 을 읽고, admin 이 아니면 아래에서 403
    if role != "admin":
        raise HTTPException(403, "지금은 관리자만 이용할 수 있어요")
    limiter.reset(ip)
    return LoginRes(user_id=admin_user, token=make_token(admin_user, role, admin_user, secret), role=role, name=admin_user)


def secrets_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


@app.get("/auth/me", response_model=Me)
def me(user: Me = Depends(require_admin)) -> Me:
    return user


class CaseReq(BaseModel):
    themes: list[Literal["theft", "missing", "fraud", "threat", "vandalism", "murder"]] = Field(min_length=1)
    players: int = Field(default=4, ge=4, le=7)
    tier: Literal["free", "paid"] = "paid"
    places: list[Place] | None = Field(default=None, description="없으면 examples/places.json")
    difficulty: int = Field(default=2, ge=1, le=3)
    duration_min: int = Field(default=40, ge=20, le=120)
    seed: int | None = None


def case_summary(out: dict) -> dict:
    case = out["case"]
    names = {s["id"]: s["name"] for s in case["suspects"]}
    return {
        "title": case["title"],
        "culprit": names.get(case["culprit_id"]),
        "suspects": len(case["suspects"]),
        "clues": len(case["clues"]),
        "too_easy": out.get("too_easy", False),
        "attempts": [a["stage"] for a in out["attempts"]],
    }


@app.post("/admin/cases", dependencies=[Depends(require_admin)])
def create_case(body: CaseReq) -> dict:
    """tier 에 따라 무료(Ollama qwen2.5:14b) / 유료(OpenAI gpt-4.1)로 사건 생성. 실패해도 서버는 계속 동작(422 + 사유)."""
    places = body.places or [Place.model_validate(p) for p in json.loads(DEFAULT_PLACES.read_text(encoding="utf-8"))]
    try:
        out = generate_case(places, body.themes, body.difficulty, body.players, body.duration_min, seed=body.seed, tier=body.tier)
    except GenerationFailed as e:
        raise HTTPException(422, {"message": str(e), "attempts": e.attempts}) from e
    u = out["usage"]
    return {
        "summary": case_summary(out),
        "tier": out.get("tier", body.tier),
        "models": out.get("models"),
        "usage": {"calls": u["calls"], "prompt_tokens": u["prompt_tokens"], "completion_tokens": u["completion_tokens"], "log": u["log"]},
        "case": out["case"],
    }
