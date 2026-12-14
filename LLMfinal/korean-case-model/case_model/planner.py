"""후보가 제한된 상황에서 객관적인 알리바이를 대조하는 사건 설계."""
from __future__ import annotations

import random

from .catalog import CATALOG, NAMES, ROLES
from .schema import Request


def build_plan(req: Request, variant: int | None = None) -> dict:
    rng = random.Random(req.seed)
    variant = rng.randrange(len(CATALOG[req.category])) if variant is None else variant
    target, incident, motive, ending = CATALOG[req.category][variant]
    names = rng.sample(NAMES, req.suspects)
    culprit_index = rng.randrange(req.suspects)
    culprit_id = f"S{culprit_index + 1}"
    suspects = []
    for i, name in enumerate(names):
        suspects.append({"id": f"S{i + 1}", "name": name, "role": ROLES[i],
                         "statement": "그 시간에는 맡은 일을 정리하고 있었어요. 자세한 순서는 기록을 확인해 주세요.",
                         "suspicious": ["자료 공개 일정에 반대했다", "당사자와 의견 충돌이 있었다", "행사 평가 결과를 걱정했다", "자신의 공로가 누락됐다고 말했다", "갑작스러운 일정 변경을 요청했다"][i]})
    # 사건 관련 행위와 발견을 분리한다. 실종/사기는 물리적 강력범죄로 바꾸지 않는다.
    action = {
        "도난": "원고나 전시물의 이동", "실종": "거짓 안내문의 전달",
        "사기": "허위 설명 자료의 제출", "협박편지": "익명 편지를 놓은 행위",
        "훼손": "전시 자료를 훼손한 행위", "살인": "피해자의 사망과 직접 관련된 현장 행위",
    }[req.category]
    facts = [
        f"이 사건의 인물과 장소는 모두 가상이다. 장소는 {req.location}이다.",
        f"조사로 확인된 사건 관련 행위는 '{action}'이며, 발생 시간은 20:10부터 20:20 사이이다.",
        "조사 대상 행위는 현장에 직접 있어야 가능했다. 원격 행위나 공범은 없다는 사실이 확인되었다.",
        "출입 기록과 전체 현장 영상으로 외부인의 개입은 배제되었다. 책임자는 아래 용의자 중 정확히 한 명이다.",
        "단서 카드의 객관적 기록은 진본이며 기록 시계는 동기화되어 있다. 인물의 진술은 별도로 검증해야 한다.",
    ]
    clues, deductions, proof_ids = [], [], []
    rooms = ["방송실", "접수실", "영상 편집실", "자료 열람실"]
    proof_kinds = [
        ("끊김 없는 행사 중계", "행사 중계 영상에는 {name}의 얼굴과 실시간 질문 응답이 내내 찍혀 있다. 독립적으로 보관된 영상 원본과 현장 진행 일지가 일치한다."),
        ("대면 접수 기록", "접수실 내부의 연속 영상과 방문자들의 대면 접수 기록에서 {name}이 계속 같은 자리에 있었음을 확인했다."),
        ("녹화된 공동 검수", "공동 검수 전체 녹화에서 {name}의 얼굴과 대화가 계속 확인된다. 녹화는 현장에서 이루어졌으며 다른 날의 파일이 아니다."),
        ("공개 낭독 영상", "낭독회 전체 영상에서 {name}이 자리를 비우지 않고 독자의 질문에 응답하는 모습이 확인된다."),
    ]
    innocents = [s for s in suspects if s["id"] != culprit_id]
    rng.shuffle(proof_kinds)
    rng.shuffle(innocents)
    for i, suspect in enumerate(innocents):
        cid = f"C{i + 1:02}"
        title, proof = proof_kinds[i]
        text = (proof.format(name=suspect["name"]) + f" 해당 기록은 20:05~20:25 전체를 포함하며, 장소는 사건 현장과 다른 {rooms[i]}이다. "
                "기록상 자리를 비운 시간은 없다.")
        requires = []
        if req.difficulty == "어려움":
            archive_id = f"A{i + 1:02}"
            clues.append({"id": archive_id, "title": f"{rooms[i]} 자료 목록", "location": "안내 데스크",
                          "text": f"{rooms[i]}의 행사 기록이 보관되어 있다. 전체 기록을 열람하면 인물과 시간을 확인할 수 있다.", "requires": []})
            requires = [archive_id]
        clues.append({"id": cid, "title": title, "location": rooms[i], "text": text, "requires": requires})
        deductions.append({"clue_id": cid, "excludes": suspect["id"], "reason": f"{suspect['name']}은 사건 시간 전체에 다른 장소에 있었으므로 현장 행위자가 될 수 없다."})
        proof_ids.append(cid)
    innocent = rng.choice(innocents)
    scene_text = {
        "도난": "보관 목록에 있던 물품이 현재 자리에는 없다. 담당자는 현장 보존을 요청했다. 없어진 물품의 원래 위치와 마지막 확인 기록을 조사할 수 있다.",
        "실종": "공식 일정과 다른 장소로 가라는 안내문이 남아 있다. 안내문의 전달자가 조사 대상이다. 실종자의 현재 위치와 안전 확인도 별도로 진행되고 있다.",
        "사기": "제출 자료의 설명과 별도 보관된 원본 기록이 일치하지 않는다. 원본의 진위는 확인됐다. 이 조사는 거짓 설명 자료를 현장에 제출한 사람을 찾는 데 초점을 둔다.",
        "협박편지": "익명 편지에는 ‘예정된 순서를 취소하세요. 감춰 둔 기록이 드러나는 것을 원치 않습니다’라는 문장이 있다. 서명은 없다. 서체만으로 작성자를 특정할 수는 없다.",
        "훼손": "이전 촬영본과 현재 상태를 비교하면 손상된 부분이 확인된다. 손상 이전 기록은 별도로 남아 있다. 누가 손상 현장에 있을 수 있었는지 확인해야 한다.",
        "살인": "조사팀은 피해자가 숨진 사실과 사건 시간대를 확인했다. 구체적인 상해 묘사 없이 현장 접근 여부와 각 인물의 시간 기록을 중심으로 조사한다.",
    }[req.category]
    clues.extend([
        {"id": "E01", "title": "최초 발견 내용", "location": "사건 현장", "text": scene_text, "requires": []},
        {"id": "M01", "title": "공개 예정이었던 자료", "location": "기록 보관실",
         "text": "행사가 끝나면 공동 작업 이력과 운영 자료를 공개할 예정이었다. 용의자 모두 자료 공개로 평가가 달라질 수 있었다. 이해관계만으로 책임자를 단정할 수 없다.", "requires": []},
        {"id": "R01", "title": "서명이 있는 항의 메모", "location": "회의실",
         "text": f"{innocent['name']}의 서명이 있는 강한 어조의 메모가 발견됐다. 날짜 부분은 접혀 있어 처음에는 읽기 어렵다.", "requires": []},
        {"id": "R02", "title": "메모의 날짜와 회의록", "location": "회의실",
         "text": f"메모를 펼치자 한 달 전의 날짜가 보였다. 같은 날 회의록은 {innocent['name']}의 항의가 행사 의자 배치 문제였으며 당일 해결되었다고 기록한다.", "requires": ["R01"]},
    ])
    rng.shuffle(clues)
    timeline = [
        {"time": "20:00", "event": "점검 모임을 마치고 각자 맡은 업무를 시작한다."},
        {"time": "20:05", "event": "별도 공간의 행사 및 업무 기록이 시작된다."},
        {"time": "20:10~20:20", "event": "사건 관련 행위가 일어난 것으로 확인된 시간대."},
        {"time": "20:25", "event": "별도 공간의 연속 기록이 끝난다."},
        {"time": "20:30", "event": incident + "."},
    ]
    reasoning = [d["reason"] for d in deductions]
    culprit = suspects[culprit_index]
    reasoning.append(f"외부인·공범·원격 행위가 배제된 조건에서 {culprit['name']}만 후보로 남는다. 단순한 동기나 수상한 태도가 아니라 객관적 기록의 조합으로 특정한다.")
    reasoning.append(f"정답 확인 후 추가 조사에서 밝혀진 동기: {motive}. 이 동기는 공개 단서만으로 먼저 확정할 수 있는 사실이 아니다.")
    return {
        "request": req.model_dump(), "variant": variant, "target": target, "incident": incident,
        "suspects": suspects, "facts": facts, "clues": clues, "timeline": timeline,
        "deductions": deductions,
        "solution": {"culprit_id": culprit_id, "motive": motive, "decisive_clue_ids": proof_ids,
                     "reasoning": reasoning, "red_herring_resolution": f"{innocent['name']}의 메모는 한 달 전 의자 배치 문제였다. R02와 해당 인물의 시간 기록이 의심을 해소한다.", "ending": ending},
        "hints": ["의견 충돌과 현장에 있을 수 있었는지는 서로 다른 문제다.", "20:10~20:20 전체를 포함하는 객관적 기록을 모아 보자.", "외부인 개입이 없다는 조건에서 각 인물의 시간 기록을 차례로 대조하자."],
    }


def validate_plan(plan: dict) -> list[str]:
    errors = []
    suspects = {s["id"] for s in plan["suspects"]}
    clues = {c["id"]: c for c in plan["clues"]}
    if len(suspects) != len(plan["suspects"]):
        errors.append("용의자 ID 중복")
    if len(clues) != len(plan["clues"]):
        errors.append("단서 ID 중복")
    remaining = suspects.copy()
    for d in plan["deductions"]:
        if d["clue_id"] not in clues or d["excludes"] not in suspects:
            errors.append("추론 참조 오류")
        remaining.discard(d["excludes"])
    if remaining != {plan["solution"]["culprit_id"]}:
        errors.append("유일한 정답을 도출할 수 없음")
    if set(plan["solution"]["decisive_clue_ids"]) != {d["clue_id"] for d in plan["deductions"]}:
        errors.append("해설의 핵심 단서 목록 불일치")
    seen = set()
    for _ in range(len(clues) + 1):
        seen |= {c["id"] for c in clues.values() if set(c["requires"]) <= seen}
    if seen != set(clues):
        errors.append("접근 불가능한 단서 또는 단서 순환")
    for d in plan["deductions"]:
        # 단 하나의 핵심 단서를 제거해도 후보가 최소 둘이어야 한다.
        others = suspects - {x["excludes"] for x in plan["deductions"] if x is not d}
        if len(others) < 2:
            errors.append("핵심 단서가 불필요하게 중복됨")
    return errors
