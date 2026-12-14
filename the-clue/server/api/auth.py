"""로그인 보안 부품: 비밀번호 해시(scrypt), 서명 토큰(HMAC-SHA256), IP별 로그인 실패 잠금. 표준 라이브러리만 씁니다.

- 비밀번호: hashlib.scrypt(n=2^14, r=8, p=1) + 무작위 솔트. 저장 형식 "scrypt$n$r$p$salt_b64$hash_b64". 원문은 어디에도 저장하지 않음.
- 비교: hmac.compare_digest.
- 토큰: "base64(payload).base64(HMAC-SHA256 서명)", payload 에 sub·role·name·exp. 서명 키 AUTH_SECRET, 기본 유효 12시간.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
TOKEN_TTL_SEC = 12 * 3600


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(user_id: str, role: str, name: str, secret: str, ttl: int = TOKEN_TTL_SEC) -> str:
    payload = _b64(json.dumps({"sub": user_id, "role": role, "name": name, "exp": int(time.time()) + ttl}, ensure_ascii=False).encode())
    sig = _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token: str, secret: str) -> dict | None:
    """서명·만료가 맞으면 {"sub", "role", "name", "exp"}, 아니면 None."""
    try:
        payload, sig = token.split(".")
    except ValueError:
        return None
    want = _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, want):
        return None
    try:
        data = json.loads(_unb64(payload))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("exp", 0) < time.time():
        return None
    return data


class LoginLimiter:
    """같은 IP 에서 WINDOW_SEC(10분) 안에 MAX_FAILS(5)번 넘게 실패하면 429."""

    MAX_FAILS = 5
    WINDOW_SEC = 600

    def __init__(self) -> None:
        self.fails: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, ip: str) -> deque[float]:
        q = self.fails[ip]
        now = time.time()
        while q and now - q[0] > self.WINDOW_SEC:
            q.popleft()
        return q

    def locked(self, ip: str) -> bool:
        return len(self._recent(ip)) >= self.MAX_FAILS

    def failed(self, ip: str) -> None:
        self._recent(ip).append(time.time())

    def reset(self, ip: str) -> None:
        self.fails.pop(ip, None)
