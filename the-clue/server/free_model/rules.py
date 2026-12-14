"""4단계 규칙 검사(코드). 오류 목록이 비면 통과입니다."""

from __future__ import annotations

import re

from .schema import CaseJson

SHOP_WORDS = ("편의점", "카페", "음식점", "식당", "마트", "베이커리", "빵집", "가게", "상점", "약국", "주점", "술집", "미용실")
HANGUL = re.compile(r"[가-힣]")
LEAK = re.compile(r"범인은|범인이다|진범|정답")
# 계획의 단서 종류 표시가 문장에 새어 나온 경우(무고·헛다리를 플레이어에게 알려 줌)
KIND_LABEL = re.compile(r"\(\s*(?:기회|수단|동기)\s*\)|헛다리|무고|수상한\s*점\s*:|혐의를\s*벗기")
# 범행 자체를 말하는 표현. 용의자 이름과 같이 나오면 '정황'이 아니라 결론을 알려 주는 단서
FIRST_PERSON = re.compile(r"제가|내가|저는|나는|저도|제\s")
CRIME_ACT = re.compile(r"훔치|훔쳤|훔친|도난\s*(?:당한\s*)?(?:물건|물품)을|범행을|저질렀|납치|빼돌|가져가|가져갔|데려가|데려갔")


# 장소를 가리키는 낱말의 끝. 단서·타임라인에서는 뒤에 장소 조사(~에서/~앞 등)가 붙은 경우만 장소 표현으로 봄(오탐 줄이기)
PLACE_NOUNS = (
    "은행", "커피숍", "카페", "편의점", "마트", "식당", "음식점", "약국", "병원", "학교", "공원", "놀이터", "정류장", "사무소",
    "정자", "도서관", "시장", "교회", "주차장", "빵집", "베이커리", "가게", "상점", "미용실", "세탁소", "우체국", "파출소",
    "경찰서", "문구점", "노래방", "주민센터", "체육관", "헬스장", "아파트", "빌라", "호텔", "모텔", "공장", "창고", "성당", "사찰",
)
_NOUN_RE = "|".join(sorted(PLACE_NOUNS, key=len, reverse=True))
PLACE_EXPR = re.compile(rf"([가-힣A-Za-z0-9]*(?:{_NOUN_RE}))\s*(?:앞에서|앞|근처에서|근처|옆에서|옆|안에서|안|에서|으로|로|에|까지)(?![가-힣])")
PLACE_WORD = re.compile(rf"([가-힣A-Za-z0-9]*(?:{_NOUN_RE}))(?![가-힣])")
# 을·를·와·과는 빼지 않음('은행마을' 이 '은행마' 가 되는 것 방지. 단서 첫 어절이 목적어인 경우는 드묾)
JOSA = re.compile(r"(?:에서|에게|으로|로|에|의|은|는|이|가|도|만|까지|부터|처럼)$")


def _stem(word: str) -> str:
    return JOSA.sub("", word)


def _allowed_place_words(place_names: list[str], categories: list[str]) -> list[str]:
    words = set()
    for n in [*place_names, *categories]:
        for w in re.findall(r"[가-힣A-Za-z0-9]+", n):
            words.add(w)
            words.add(re.sub(r"\d+$", "", w))  # 한빛마트24 → 한빛마트
    return [w for w in words if w]


def unknown_places(text: str, allowed: list[str], require_particle: bool = True) -> list[str]:
    """text 에서 장소 낱말을 찾아, 장소 목록 이름·종류의 낱말(또는 그 끝부분)과 맞지 않는 것을 돌려줌.
    예: 목록이 '은행마을 관리사무소, 은행나무 정자, 카페 모퉁이' 일 때 '은행에서'·'커피숍 앞' 은 걸리고 '정자에서'·'사무소에' 는 통과."""
    found = []
    for m in (PLACE_EXPR if require_particle else PLACE_WORD).finditer(text):
        w = m.group(1)
        # '정류장' 은 '버스정류장' 의 끝부분이라 허용, '은행' 은 어떤 목록 낱말의 끝부분도 아니라 위반
        if not any(a.endswith(w) for a in allowed):
            found.append(w)
    return found


def first_word(text: str, place_names: list[str] | None = None) -> str:
    """단서 첫머리. 장소 이름(여러 어절)으로 시작하면 그 장소 이름 전체를 첫머리로 봄
    (은행나무 정자 / 은행나무 버스정류장 처럼 앞 어절이 같은 서로 다른 장소를 구분)."""
    t = text.strip()
    for n in sorted(place_names or [], key=len, reverse=True):
        if t.startswith(n):
            return n
    m = re.match(r"([가-힣A-Za-z0-9]+)", t)
    return _stem(m.group(1)) if m else ""


def _min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


PLAYERS_MIN, PLAYERS_MAX = 4, 7  # 앱 src/lib/players.ts 와 같은 값. 용의자 수 = 인원 수(MuSR 방식)
SUSPECTS_MAX = 8  # 사건 틀(case_templates) 9·10단계는 용의자 8명
NO_CULPRIT = "none"  # 범인 없는 사건(answer_type "reason")의 culprit_id


def check_case(
    case: CaseJson,
    place_categories: dict[str, str],
    walk_min: dict[tuple[str, str], int] | None = None,
    expected_suspects: int | None = None,
    place_names: dict[str, str] | None = None,
    target: str | None = None,
    expected_clues: int | None = None,
    story_places: list[str] | None = None,
) -> list[str]:
    """place_names(place_id→이름)를 주면 단서·타임라인·역할의 장소명 검사, target(피해자·피해 대상)을 주면 이름 겹침 검사."""
    errs: list[str] = []
    sids = [s.id for s in case.suspects]
    cids = [c.id for c in case.clues]
    pids = set(place_categories)

    if len(set(sids)) != len(sids):
        errs.append("용의자 id 중복")
    if expected_suspects is not None and len(sids) != expected_suspects:
        errs.append(f"용의자가 인원 수({expected_suspects}명)와 다름: {len(sids)}명")
    if not PLAYERS_MIN <= len(sids) <= SUSPECTS_MAX:
        errs.append(f"용의자는 {PLAYERS_MIN}~{SUSPECTS_MAX}명이어야 함")
    if len(set(cids)) != len(cids):
        errs.append("단서 id 중복")
    if expected_clues is not None and len(cids) != expected_clues:
        errs.append(f"단서 수가 사건 틀({expected_clues}개)과 다름: {len(cids)}개")
    no_culprit = case.culprit_id == NO_CULPRIT  # 범인 없는 사건(사고·실수 등)
    if (not no_culprit and case.culprit_id not in sids) or case.solution.culprit_id != case.culprit_id:
        errs.append("culprit_id 가 용의자 목록·solution 과 맞지 않음")

    # 수단·동기·기회: 범인만 3개, 무고는 2개(범인 없는 사건은 모두 무고)
    for s in case.suspects:
        n = sum([s.means, s.motive, s.opportunity])
        if s.id == case.culprit_id and n != 3:
            errs.append(f"범인 {s.id} 의 수단·동기·기회가 3개가 아님")
        if s.id != case.culprit_id and n != 2:
            errs.append(f"무고한 {s.id} 의 수단·동기·기회가 2개가 아님")

    # 장소
    if case.crime_place_id not in pids:
        errs.append("crime_place_id 가 장소 목록에 없음")
    elif any(w in place_categories[case.crime_place_id] for w in SHOP_WORDS):
        errs.append("가게를 범행 장소로 씀(상점 보호 규칙)")
    for c in case.clues:
        if c.place_id not in pids:
            errs.append(f"단서 {c.id} 의 장소가 목록에 없음")
    for e in case.timeline:
        if e.place_id not in pids:
            errs.append(f"타임라인 '{e.event}' 의 장소가 목록에 없음")
        if e.actor is not None and e.actor not in sids:
            errs.append(f"타임라인 '{e.event}' 의 인물이 용의자 목록에 없음")

    # 시간
    try:
        ws, we = _min(case.time_window.start), _min(case.time_window.end)
        if we <= ws:
            errs.append("time_window 끝이 시작보다 빠름")
        times = [_min(e.time) for e in case.timeline]
        if times != sorted(times):
            errs.append("타임라인이 시간순이 아님")
        crime_events = [
            e for e in case.timeline
            if (no_culprit or e.actor == case.culprit_id) and e.place_id == case.crime_place_id and ws <= _min(e.time) <= we
        ]
        if not crime_events:
            errs.append("사건 시간대에 사건 장소에서 일어난 일이 타임라인에 없음" if no_culprit else "범행 시간대에 범인이 범행 장소에 있는 사건이 타임라인에 없음")
    except ValueError:
        errs.append("시각 형식이 HH:MM 이 아님")

    # 이동 시간: 같은 인물이 연달아 다른 장소에 나타나면 도보 시간 이상 간격이 있어야 함
    if walk_min:
        last: dict[str, tuple[int, str]] = {}
        for e in case.timeline:
            if e.actor is None:
                continue
            t = _min(e.time)
            if e.actor in last:
                pt, pp = last[e.actor]
                need = walk_min.get((pp, e.place_id), 0)
                if pp != e.place_id and t - pt < need:
                    errs.append(f"{e.actor} 가 {pp}→{e.place_id} 를 {t - pt}분에 이동(도보 {need}분 필요)")
            last[e.actor] = (t, e.place_id)

    # 단서 의존 그래프 순환
    graph = {c.id: c.requires for c in case.clues}
    for c in case.clues:
        for r in c.requires:
            if r not in graph:
                errs.append(f"단서 {c.id} 가 없는 단서 {r} 를 요구함")
    state: dict[str, int] = {}

    def dfs(n: str) -> bool:
        state[n] = 1
        for m in graph.get(n, []):
            if state.get(m) == 1 or (state.get(m) is None and m in graph and dfs(m)):
                return True
        state[n] = 2
        return False

    if any(state.get(n) is None and dfs(n) for n in graph):
        errs.append("단서 의존 그래프에 순환이 있음")

    # 알리바이 충돌: 핵심 단서 중 하나는 범인 알리바이를 반박해야 함
    if not no_culprit and not any(c.contradicts == f"{case.culprit_id}.alibi" for c in case.clues if c.id in case.solution.key_clues):
        errs.append("범인 알리바이를 반박하는 핵심 단서가 없음")
    for k in case.solution.key_clues:
        if k not in cids:
            errs.append(f"핵심 단서 {k} 가 단서 목록에 없음")

    # 문장 품질: 한국어인지, 정답 누설이 없는지
    # 단서에서는 '김민수' 대신 '민수'처럼 이름만 부르는 경우가 많아 둘 다 찾음
    suspect_names = [n for s in case.suspects if s.name for n in {s.name, s.name[1:] if len(s.name) == 3 else s.name}]
    for c in case.clues:
        if not HANGUL.search(c.fact):
            errs.append(f"단서 {c.id} 문장이 한국어가 아님")
        if LEAK.search(c.fact):
            errs.append(f"단서 {c.id} 문장이 정답을 직접 말함")
        if KIND_LABEL.search(c.fact):
            errs.append(f"단서 {c.id} 문장에 단서 종류 표시(기회·헛다리·무고 등)가 들어감")
        if CRIME_ACT.search(c.fact) and any(n in c.fact for n in suspect_names):
            errs.append(f"단서 {c.id} 가 인물의 범행 자체를 말함(정황만 보여 줄 것)")
    for s in case.suspects:
        # 1인칭으로 범행을 인정할 때만(“누군가 데려갔을까 무섭다” 같은 추측은 허용)
        if CRIME_ACT.search(s.first_line) and FIRST_PERSON.search(s.first_line):
            errs.append(f"용의자 {s.id} 첫 대사가 범행을 말함")
    for s in case.suspects:
        if not HANGUL.search(s.name):
            errs.append(f"용의자 {s.id} 이름이 한국어가 아님")
    names = [s.name for s in case.suspects]
    if len(set(names)) != len(names):
        errs.append("용의자 이름 중복")
    # 이름 겹침: 성만 다르고 이름이 같은 용의자(김민지·최민지), 피해자와 겹치는 용의자 이름
    given = [n[1:] for n in names if len(n) == 3]
    if len(set(given)) != len(given):
        dup = sorted({g for g in given if given.count(g) > 1})
        errs.append(f"용의자 이름이 서로 겹침(이름 {', '.join(dup)})")
    if target:
        clash = [n for n in names if n in target or (len(n) == 3 and n[1:] in target)]
        if clash:
            errs.append(f"용의자 이름이 피해자·피해 대상과 겹침: {', '.join(clash)}")

    # 단서 첫머리 다양성: 같은 첫 어절로 시작하는 단서가 절반을 넘으면 위반
    if len(case.clues) >= 3:
        firsts = [first_word(c.fact, list((place_names or {}).values())) for c in case.clues]
        top = max(set(firsts), key=firsts.count)
        if top and firsts.count(top) * 2 > len(firsts):
            errs.append(f"단서 {firsts.count(top)}/{len(firsts)}개가 같은 말('{top}')로 시작함")

    # 장소명: 목록에 없는 장소가 단서·타임라인·역할에 나오면 위반
    if place_names:
        allowed = _allowed_place_words(list(place_names.values()), list(place_categories.values()))
        for c in case.clues:
            bad = unknown_places(c.fact, allowed)
            if bad:
                errs.append(f"단서 {c.id} 에 목록에 없는 장소: {', '.join(bad)}")
        # 타임라인(진상 해설용)에는 사건 틀 이야기 속 장소(예: 문구점·세탁소)도 허용
        story = allowed + _allowed_place_words(story_places or [], [])
        for e in case.timeline:
            bad = unknown_places(e.event, story)
            if bad:
                errs.append(f"타임라인 '{e.event[:20]}' 에 목록에 없는 장소: {', '.join(bad)}")
        # 역할(role)은 검사하지 않음: '교회 집사', '헬스장 트레이너'처럼 직업 설명에 나오는 장소는 사건 장소가 아님
        # (gpt-4.1 실측에서 역할 장소 검사가 규칙 탈락 15회 중 14회를 차지)
    return errs
