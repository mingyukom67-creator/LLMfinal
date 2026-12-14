"""게임 상태 저장(SQLite). 게임 하나를 JSON 한 덩어리로 저장합니다(처음 단계라 단순하게).

DB 파일: GAMES_DB(기본 server/data/games.db, git 제외). 동의 이력은 consents 테이블에 따로.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "games.db"


class GameStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = str(path or os.getenv("GAMES_DB") or DEFAULT_DB)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.lock = threading.RLock()
        with self.lock:
            self.db.execute("CREATE TABLE IF NOT EXISTS games (id TEXT PRIMARY KEY, user_id TEXT, created REAL, data TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS consents (user_id TEXT, type TEXT, version TEXT, created REAL)")
            self.db.commit()

    def put(self, game: dict) -> None:
        with self.lock:
            self.db.execute(
                "INSERT OR REPLACE INTO games (id, user_id, created, data) VALUES (?, ?, ?, ?)",
                (game["id"], game["user_id"], game["created_at"], json.dumps(game, ensure_ascii=False)),
            )
            self.db.commit()

    def get(self, game_id: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT data FROM games WHERE id = ?", (game_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def update(self, game_id: str, fn) -> dict:
        """읽고 fn(game) 으로 바꾼 뒤 저장(한 번에 하나씩)."""
        with self.lock:
            g = self.get(game_id)
            if g is None:
                raise KeyError(game_id)
            fn(g)
            self.put(g)
            return g

    def add_consent(self, user_id: str, type_: str, version: str) -> None:
        with self.lock:
            self.db.execute("INSERT INTO consents VALUES (?, ?, ?, ?)", (user_id, type_, version, time.time()))
            self.db.commit()
