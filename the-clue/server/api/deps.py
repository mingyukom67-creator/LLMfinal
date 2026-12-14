"""로그인 확인 의존성(main·game 라우터가 같이 씀)."""

from __future__ import annotations

import os

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel

from .auth import read_token


class Me(BaseModel):
    user_id: str
    role: str
    name: str


def auth_secret() -> str:
    s = os.getenv("AUTH_SECRET", "")
    if not s:
        raise HTTPException(503, "서버 설정이 끝나지 않았어요(AUTH_SECRET 없음). python -m api.set_admin 을 실행하세요")
    return s


def current_user(authorization: str | None = Header(default=None)) -> Me:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "로그인이 필요해요")
    data = read_token(authorization.removeprefix("Bearer ").strip(), auth_secret())
    if not data:
        raise HTTPException(401, "로그인이 만료됐어요. 다시 로그인해 주세요")
    return Me(user_id=data["sub"], role=data.get("role", ""), name=data.get("name", data["sub"]))


def require_admin(me: Me = Depends(current_user)) -> Me:
    """지금은 관리자만 이용합니다. 토큰이 없거나 틀리면 401, 관리자가 아니면 403."""
    if me.role != "admin":
        raise HTTPException(403, "지금은 관리자만 이용할 수 있어요")
    return me
