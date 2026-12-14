"""1·2단계: 카카오 로컬 API로 내 주변 실제 장소를 모으고 걷는 순서로 정렬합니다.

- 키: KAKAO_REST_API_KEY(서버 전용). 장소 이름·좌표는 게임 동안만 쓰고 따로 쌓아 두지 않습니다.
- 고르는 규칙: 반경 안에서 서로 SPACING_M 이상 떨어진 5곳, 그중 가게가 아닌 곳(공원·정류장·공공기관 등) 최소 1곳(범행 장소용),
  같은 종류는 최대 2곳. 순서는 시작 위치에서 가까운 곳부터 차례로(최근접 이웃), 범행 장소 후보는 뒤쪽에 오게 합니다.
"""

from __future__ import annotations

import math
import os
import random

import httpx

from free_model.rules import SHOP_WORDS
from free_model.schema import Place

API = "https://dapi.kakao.com/v2/local/search"
# 카테고리 그룹: 편의점·카페·공공기관·관광명소·지하철역·문화시설·학교·은행·약국
CATEGORIES = ["CS2", "CE7", "PO3", "AT4", "SW8", "CT1", "SC4", "BK9", "PM9"]
# 카테고리가 없는 '공원·정류장'은 키워드로
KEYWORDS = ["공원", "버스정류장", "놀이터"]
SPACING_M = 80
N_PLACES = 5


class PlacesUnavailable(RuntimeError):
    pass


def distance_m(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


KEYWORD_CATEGORY = {"공원": "공원", "버스정류장": "정류장", "놀이터": "놀이터"}


def keyword_matches(query: str, doc: dict) -> bool:
    return KEYWORD_CATEGORY.get(query, query) in (doc.get("category_name") or "")


def _short_category(doc: dict) -> str:
    if doc.get("category_group_name"):
        return doc["category_group_name"]
    parts = [p.strip() for p in (doc.get("category_name") or "").split(">") if p.strip()]
    return parts[-1] if parts else "장소"


def fetch_candidates(lat: float, lng: float, radius_m: int, http: httpx.Client | None = None) -> list[dict]:
    key = os.getenv("KAKAO_REST_API_KEY", "")
    if not key:
        raise PlacesUnavailable("서버에 KAKAO_REST_API_KEY 가 없어 주변 장소를 찾을 수 없어요")
    http = http or httpx.Client(timeout=10)
    h = {"Authorization": f"KakaoAK {key}"}
    base = {"x": lng, "y": lat, "radius": radius_m, "size": 15, "sort": "distance"}
    docs: dict[str, dict] = {}
    try:
        for code in CATEGORIES:
            r = http.get(f"{API}/category.json", params={**base, "category_group_code": code}, headers=h)
            r.raise_for_status()
            for d in r.json().get("documents", []):
                docs.setdefault(d["id"], d)
        for q in KEYWORDS:
            r = http.get(f"{API}/keyword.json", params={**base, "query": q}, headers=h)
            r.raise_for_status()
            for d in r.json().get("documents", []):
                # 이름에만 '공원'이 들어간 업체(예: '○○추모공원'이 제조업) 제외: 카카오 분류에 같은 말이 있어야 함
                if keyword_matches(q, d):
                    docs.setdefault(d["id"], d)
    except httpx.HTTPError as e:
        raise PlacesUnavailable(f"카카오 장소 검색 실패: {e}") from e
    return list(docs.values())


def is_shop(name: str, category: str) -> bool:
    return any(w in category or w in name for w in SHOP_WORDS)


def pick_places(docs: list[dict], lat: float, lng: float, rng: random.Random, n: int = N_PLACES) -> list[Place]:
    """후보에서 n곳 고르고 걷는 순서로 정렬. 간격이 넓어 모자라면 간격을 줄여(80→50→30m) 다시 고름."""
    last: PlacesUnavailable | None = None
    for spacing, per_cat in ((SPACING_M, 2), (50, 3), (30, 4)):
        try:
            return _pick(docs, lat, lng, random.Random(rng.random()), n, spacing, per_cat)
        except PlacesUnavailable as e:
            last = e
    raise last  # type: ignore[misc]


def _pick(docs: list[dict], lat: float, lng: float, rng: random.Random, n: int, spacing: float, max_per_cat: int) -> list[Place]:
    """place_id 는 place_01.. 순서대로."""
    cands = []
    for d in docs:
        try:
            plat, plng = float(d["y"]), float(d["x"])
        except (KeyError, ValueError):
            continue
        name, cat = d.get("place_name", "").strip(), _short_category(d)
        if not name:
            continue
        cands.append({"name": name, "category": cat, "lat": plat, "lng": plng, "shop": is_shop(name, cat)})
    rng.shuffle(cands)
    # 가게가 아닌 곳을 먼저 하나 확보(범행 장소용)
    cands.sort(key=lambda c: c["shop"])
    chosen: list[dict] = []
    per_cat: dict[str, int] = {}
    for c in cands:
        if len(chosen) >= n:
            break
        if per_cat.get(c["category"], 0) >= max_per_cat:
            continue
        if any(distance_m(c["lat"], c["lng"], o["lat"], o["lng"]) < spacing for o in chosen):
            continue
        if any(c["name"] == o["name"] for o in chosen):
            continue
        chosen.append(c)
        per_cat[c["category"]] = per_cat.get(c["category"], 0) + 1
    if len(chosen) < max(3, n) or all(c["shop"] for c in chosen):
        raise PlacesUnavailable(f"주변에서 단서 장소(가게가 아닌 곳 포함 {n}곳)를 찾지 못했어요. 반경을 넓히거나 다른 곳에서 시작해 주세요")

    # 걷는 순서: 시작점에서 가장 가까운 곳부터 차례로. 범행 장소 후보(가게 아님)는 마지막 쪽에 남겨 둠
    crime = next(c for c in reversed(chosen) if not c["shop"])
    rest = [c for c in chosen if c is not crime]
    order, cur = [], (lat, lng)
    while rest:
        nxt = min(rest, key=lambda c: distance_m(cur[0], cur[1], c["lat"], c["lng"]))
        order.append(nxt)
        rest.remove(nxt)
        cur = (nxt["lat"], nxt["lng"])
    order.append(crime)
    return [
        Place(place_id=f"place_{i:02d}", name=c["name"], category=c["category"], lat=c["lat"], lng=c["lng"])
        for i, c in enumerate(order, start=1)
    ]


def collect_places(
    lat: float, lng: float, radius_m: int, rng: random.Random | None = None, http: httpx.Client | None = None, n: int = N_PLACES
) -> list[Place]:
    return pick_places(fetch_candidates(lat, lng, radius_m, http), lat, lng, rng or random.Random(), n=n)
