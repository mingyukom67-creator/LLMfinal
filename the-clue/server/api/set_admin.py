"""관리자 계정 설정 도구. 사용자가 직접 실행합니다(비밀번호는 본인이 정하고, 원문은 어디에도 저장하지 않음).

    cd server
    python -m api.set_admin

아이디와 비밀번호(두 번)를 입력하면 scrypt 해시를 만들어 the-clue\\.env.local 에
ADMIN_USERNAME, ADMIN_PASSWORD_HASH 를 쓰고(있으면 바꿈), AUTH_SECRET 이 없으면 무작위 값을 만들어 넣습니다.
다른 줄(카카오·Gemini·OpenAI 키 등)은 그대로 둡니다. 값은 화면에 출력하지 않습니다.
"""

from __future__ import annotations

import getpass
import re
import secrets
from pathlib import Path

from .auth import hash_password

ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env.local"
MIN_LEN = 10


def upsert_env(path: Path, values: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if m and m.group(1) in values:
            lines[i] = f"{m.group(1)}={values[m.group(1)]}"
            done.add(m.group(1))
    lines += [f"{k}={v}" for k, v in values.items() if k not in done]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def has_value(path: Path, key: str) -> bool:
    if not path.exists():
        return False
    return any(re.match(rf"\s*{key}\s*=\s*\S+", l) for l in path.read_text(encoding="utf-8").splitlines())


def main() -> None:
    username = input("관리자 아이디: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise SystemExit("아이디는 영문·숫자·_.- 3~32자")
    pw = getpass.getpass(f"비밀번호({MIN_LEN}자 이상, 화면에 안 보임): ")
    if len(pw) < MIN_LEN:
        raise SystemExit(f"비밀번호는 {MIN_LEN}자 이상이어야 합니다")
    if pw != getpass.getpass("한 번 더: "):
        raise SystemExit("두 비밀번호가 다릅니다")
    values = {"ADMIN_USERNAME": username, "ADMIN_PASSWORD_HASH": hash_password(pw)}
    if not has_value(ENV_FILE, "AUTH_SECRET"):
        values["AUTH_SECRET"] = secrets.token_urlsafe(48)
    upsert_env(ENV_FILE, values)
    print(f"저장했습니다: {ENV_FILE} ({', '.join(values)})")
    print("서버를 다시 켜면 적용됩니다: uvicorn api.main:app --port 8000")


if __name__ == "__main__":
    main()
