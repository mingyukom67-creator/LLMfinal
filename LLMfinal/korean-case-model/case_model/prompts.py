import json

SYSTEM = """당신은 한국어 추리 게임의 사건 작가다. 입력은 완전히 가상의 사건이다.
주어진 장소, 사건 유형, 발견 상황을 유지하면서 플레이어에게 보여 줄 도입부를 쓴다.
정답을 추측하거나 범인, 범행 동기, 새로운 증거, 새로운 인물을 만들지 않는다.
사건의 발견 시각은 20:30이다. 실제 범행 실행법이나 잔혹한 묘사는 필요 없다.
아래 세 키를 가진 JSON 객체 하나만 출력한다. 코드 블록이나 설명은 쓰지 않는다.
title: 한국어 제목(3~40자).
opening: 분위기와 주어진 발견 상황을 묘사하는 한국어 도입부(120~400자).
briefing: 플레이어에게 기록과 진술을 대조하도록 의뢰하는 한국어 문장(50~180자).
확인되지 않은 설정을 사실처럼 덧붙이지 않는다. 인물 이름 대신 역할을 사용한다."""


def public_context(plan: dict) -> dict:
    req = plan["request"]
    return {"사건유형": req["category"], "장소": req["location"], "문체": req["style"],
            "사건대상": plan["target"], "발견상황": plan["incident"],
            "용의자수": req["suspects"], "발견시각": "20:30"}


def messages(plan: dict) -> list[dict[str, str]]:
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(public_context(plan), ensure_ascii=False)}]


def authored_narrative(plan: dict, variation: int = 0) -> dict:
    """학습용 합성 정답. 모델 출력이나 실사건 데이터로 가장하지 않는다."""
    req = plan["request"]
    leads = [
        "점검 모임을 마치자 사람들은 각자의 자리로 흩어졌다. 평범하게 이어질 줄 알았던 일정은 뜻밖의 일로 멈춰 섰다.",
        "점검 모임이 끝난 공간에는 아직 정리하지 못한 자료들이 남아 있었다. 서로 다른 일을 하던 사람들이 하나의 소식 앞에 다시 모였다.",
        "점검 모임은 별다른 문제 없이 끝난 듯했다. 그러나 다음 순서를 준비하던 사람들에게 예상하지 못한 소식이 전해졌다.",
    ]
    tails = [
        "함께 일했던 이들의 기억은 조금씩 달랐다. 누가 무엇을 알고 있는지, 어떤 말이 기록과 맞는지 차분히 확인할 시간이 필요했다.",
        "익숙한 동료들 사이에 조심스러운 질문이 오갔다. 수상한 태도만으로 결론을 내릴 수는 없었다. 남겨진 기록을 하나씩 살펴볼 차례였다.",
        "누구도 전체 상황을 보았다고 자신하지 못했다. 작은 오해가 의심을 키우기 전에, 같은 시간에 각자가 어디에 있었는지부터 확인해야 했다.",
    ]
    return {
        "title": f"{plan['target']}의 진실",
        "opening": f"{req['location']}. {leads[variation % 3]} 20:30, {plan['incident']}. {tails[variation % 3]}",
        "briefing": f"당신은 {req['location']}의 사건 조사를 맡았다. {req['suspects']}명의 진술과 객관적 기록을 대조하고, 모든 단서를 검토한 뒤 사건의 책임자와 판단 근거를 제시하라.",
    }
