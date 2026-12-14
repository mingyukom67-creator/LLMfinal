"""API 서버: 로그인, 관리자 전용 접근, 잠금, 관리자 사건 생성(가짜 생성기). 계정·비밀번호는 이 파일 안에서만 만든 테스트 값."""

import os

os.environ.setdefault("THE_CLUE_SKIP_ENV_FILE", "1")  # 실제 .env.local(키)을 읽지 않음

import pytest
from fastapi.testclient import TestClient

from api import main as M
from api.auth import hash_password, make_token, read_token, verify_password

ADMIN = "boss"
ADMIN_PW = "test-admin-pass-123"
SECRET = "test-secret"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", ADMIN)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password(ADMIN_PW))
    monkeypatch.setenv("AUTH_SECRET", SECRET)
    M.limiter.fails.clear()
    return TestClient(M.app)


def login(c, user, pw):
    return c.post("/auth/login", json={"username": user, "password": pw})


def auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_scrypt_hash_and_token():
    h = hash_password("correct horse battery")
    assert h.startswith("scrypt$") and "correct" not in h
    assert verify_password("correct horse battery", h) and not verify_password("wrong", h)
    t = make_token("boss", "admin", "boss", "k")
    assert read_token(t, "k")["role"] == "admin"
    assert read_token(t, "other-key") is None


def test_login_success_and_me(client):
    r = login(client, ADMIN, ADMIN_PW)
    assert r.status_code == 200
    body = r.json()
    assert {k: body[k] for k in ("user_id", "role", "name")} == {"user_id": ADMIN, "role": "admin", "name": ADMIN}
    assert client.get("/auth/me", headers=auth(body["token"])).json() == {"user_id": ADMIN, "role": "admin", "name": ADMIN}


def test_login_failures(client):
    for user, pw in ((ADMIN, "wrong-password"), ("nobody", ADMIN_PW)):
        r = login(client, user, pw)
        assert r.status_code == 401 and r.json()["detail"] == "아이디 또는 비밀번호가 맞지 않아요"


def test_lockout_after_five_failures(client):
    for _ in range(5):
        assert login(client, ADMIN, "wrong-password").status_code == 401
    r = login(client, ADMIN, ADMIN_PW)  # 맞는 비밀번호여도 같은 IP 는 잠김
    assert r.status_code == 429


def test_token_required_expired_and_non_admin(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers=auth("bogus.token")).status_code == 401
    expired = make_token(ADMIN, "admin", ADMIN, SECRET, ttl=-1)
    assert client.get("/auth/me", headers=auth(expired)).status_code == 401
    forged = make_token(ADMIN, "admin", ADMIN, "not-the-secret")
    assert client.get("/auth/me", headers=auth(forged)).status_code == 401
    user_tok = make_token("player", "user", "player", SECRET)  # 일반 사용자 토큰
    r = client.get("/auth/me", headers=auth(user_tok))
    assert r.status_code == 403 and r.json()["detail"] == "지금은 관리자만 이용할 수 있어요"


def test_admin_cases_only_for_admin_and_paid_default(client, monkeypatch):
    seen = {}

    def fake_generate(places, themes, difficulty, players, duration_min, seed=None, tier="free"):
        seen.update(tier=tier, players=players, themes=themes, n_places=len(places))
        case = {"title": "가짜 사건", "culprit_id": "s1", "suspects": [{"id": "s1", "name": "김가짜"}], "clues": [{}, {}]}
        usage = {"calls": 4, "prompt_tokens": 100, "completion_tokens": 50, "log": [{"purpose": "design", "model": "gpt-4.1", "tier": tier}]}
        return {"case": case, "attempts": [{"stage": "passed"}], "too_easy": False, "tier": tier, "models": {"design": "gpt-4.1"}, "usage": usage}

    monkeypatch.setattr(M, "generate_case", fake_generate)
    body = {"themes": ["theft"], "players": 5}
    assert client.post("/admin/cases", json=body).status_code == 401
    assert client.post("/admin/cases", json=body, headers=auth(make_token("p", "user", "p", SECRET))).status_code == 403
    tok = login(client, ADMIN, ADMIN_PW).json()["token"]
    r = client.post("/admin/cases", json=body, headers=auth(tok))
    assert r.status_code == 200
    out = r.json()
    assert seen["tier"] == "paid" and seen["players"] == 5 and seen["n_places"] >= 3  # places 없으면 examples/places.json
    assert out["summary"] == {"title": "가짜 사건", "culprit": "김가짜", "suspects": 1, "clues": 2, "too_easy": False, "attempts": ["passed"]}
    assert out["usage"]["prompt_tokens"] == 100 and out["usage"]["log"][0]["model"] == "gpt-4.1"


def test_paid_without_key_is_422_not_crash(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PAID_LLAMA_PROVIDER", raising=False)
    tok = login(client, ADMIN, ADMIN_PW).json()["token"]
    r = client.post("/admin/cases", json={"themes": ["theft"], "tier": "paid"}, headers=auth(tok))
    assert r.status_code == 422 and "OPENAI_API_KEY" in r.json()["detail"]["message"]
    assert client.get("/health").json() == {"ok": True}


def test_missing_server_config_is_503(client, monkeypatch):
    monkeypatch.delenv("AUTH_SECRET")
    assert login(client, ADMIN, ADMIN_PW).status_code == 503


def test_set_admin_upsert_env_keeps_other_lines(tmp_path):
    """set_admin 은 ADMIN_*·AUTH_SECRET 줄만 쓰거나 바꾸고 다른 줄(다른 키)은 그대로 둠. (도구 자체는 사용자가 직접 실행)"""
    from api.set_admin import has_value, upsert_env

    f = tmp_path / ".env.local"
    f.write_text("EXPO_PUBLIC_KAKAO_JS_KEY=abc\nADMIN_USERNAME=old\n# 주석\n", encoding="utf-8")
    upsert_env(f, {"ADMIN_USERNAME": "boss", "ADMIN_PASSWORD_HASH": "scrypt$x"})
    lines = f.read_text(encoding="utf-8").splitlines()
    assert lines == ["EXPO_PUBLIC_KAKAO_JS_KEY=abc", "ADMIN_USERNAME=boss", "# 주석", "ADMIN_PASSWORD_HASH=scrypt$x"]
    assert has_value(f, "ADMIN_USERNAME") and not has_value(f, "AUTH_SECRET")


def test_cors_origins_from_env(monkeypatch):
    """CORS_ORIGINS 로 웹 주소 허용. 없으면 로컬 Expo 웹 두 곳만. 허용한 곳만 응답 헤더가 붙음."""
    import importlib

    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert M.cors_origins() == ["http://localhost:8081", "http://localhost:19006"]
    monkeypatch.setenv("CORS_ORIGINS", " https://the-clue.pages.dev/ , https://theclue.example ")
    assert M.cors_origins() == ["https://the-clue.pages.dev", "https://theclue.example"]
    mod = importlib.reload(M)  # 미들웨어는 앱을 만들 때 읽으므로 다시 불러와 확인
    try:
        c = TestClient(mod.app)
        ok = c.get("/health", headers={"Origin": "https://the-clue.pages.dev"})
        assert ok.headers.get("access-control-allow-origin") == "https://the-clue.pages.dev"
        bad = c.get("/health", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in bad.headers
    finally:
        monkeypatch.delenv("CORS_ORIGINS")
        importlib.reload(M)
