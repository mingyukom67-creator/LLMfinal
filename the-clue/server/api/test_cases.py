"""관리자용 '테스트 사건': 미리 만들어 둔 사건(data/test_cases.json)을 AI 생성 없이 바로 시작.

사건 글에 들어 있는 장소 이름·좌표는 플레이어 주변 실제 장소로 바꿔 끼웁니다(카카오 실패 시 원래 장소 그대로).
미리 만들기: python -m tools.make_test_cases
"""
from __future__ import annotations

import json
import os
import random
import threading
from pathlib import Path

PATH = Path(os.getenv("TEST_CASES_PATH", Path(__file__).resolve().parents[1] / "data" / "test_cases.json"))
_lock = threading.Lock()
_cache: list[dict] | None = None


def load_all(fresh: bool = False) -> list[dict]:
    global _cache
    with _lock:
        if _cache is None or fresh:
            _cache = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else []
        return list(_cache)


def save_all(data: list[dict]) -> None:
    global _cache
    with _lock:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(PATH)
        _cache = list(data)


def available() -> dict[str, list[int]]:
    """테마별로 준비된 사건 번호."""
    out: dict[str, list[int]] = {}
    for e in load_all(fresh=True):
        out.setdefault(e["theme"], []).append(e["level"])
    return {k: sorted(set(v)) for k, v in out.items()}


def pick(theme: str, case_no: int, rng: random.Random) -> dict | None:
    """같은 테마의 같은 번호 → 없으면 가장 가까운 번호. 0 이면 그 테마에서 무작위.
    테마에 하나도 없으면 다른 테마의 사건으로(미리 만든 사건이 아예 없을 때만 None)."""
    data = load_all(fresh=True)
    pool = [e for e in data if e["theme"] == theme] or data
    if not pool:
        return None
    if case_no == 0:
        return rng.choice(pool)
    best = min(abs(e["level"] - case_no) for e in pool)
    return rng.choice([e for e in pool if abs(e["level"] - case_no) == best])


def relocate(entry: dict, new_places: list[dict] | None) -> tuple[list[dict], dict]:
    """미리 만든 사건의 장소를 새 장소로 바꿈. place_id 는 그대로 두고 이름·분류·좌표만 바꾸고, 글 속 이름도 바꿈."""
    old = entry["places"]
    case = entry["case"]
    if not new_places or len(new_places) < len(old):
        return [dict(p) for p in old], json.loads(json.dumps(case))
    pairs = list(zip(old, new_places))
    text = json.dumps(case, ensure_ascii=False)
    # 긴 이름부터 바꿔야 '스타벅스 시청점' 안의 '스타벅스' 같은 겹침이 안 생김. 두 단계로 바꿔 새 이름끼리 엉키지 않게
    order = sorted(range(len(pairs)), key=lambda i: -len(pairs[i][0]["name"]))
    for i in order:
        text = text.replace(pairs[i][0]["name"], f"\u0000P{i}\u0000")
    for i, (_, n) in enumerate(pairs):
        text = text.replace(f"\u0000P{i}\u0000", n["name"])
    places = [{**o, "name": n["name"], "category": n["category"], "lat": n["lat"], "lng": n["lng"]} for o, n in pairs]
    return places, json.loads(text)
