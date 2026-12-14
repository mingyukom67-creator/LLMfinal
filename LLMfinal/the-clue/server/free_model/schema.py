"""사건 JSON 스키마.

- CaseJson: 개발 명세 '사건 JSON'(3단계 Structured Output) 형식. 4·5단계(규칙 검사·Solver)가 이 형식을 읽습니다.
- LlmCaseText: 무료 모델에서 Llama 가 채우는 부분. 추리 구조(누가 범인인지, 수단·동기·기회,
  단서 순서와 의존 관계)는 MuSR 뼈대에서 코드로 정하고, Llama 는 한국어 문장만 씁니다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Theme = Literal["theft", "missing", "fraud", "threat", "vandalism", "murder"]

THEME_KO: dict[str, str] = {
    "theft": "도난",
    "missing": "실종",
    "fraud": "사기",
    "threat": "협박 편지",
    "vandalism": "기물 훼손",
    "murder": "살인",
}


class Place(BaseModel):
    """1·2단계(장소 수집·동선 계산)의 출력. 순서대로 방문합니다."""

    place_id: str
    name: str  # 카카오 로컬에서 실시간 조회한 표시 이름(저장하지 않음)
    category: str
    lat: float
    lng: float


class TimeWindow(BaseModel):
    start: str = Field(pattern=r"^\d{2}:\d{2}$")
    end: str = Field(pattern=r"^\d{2}:\d{2}$")


# ── Llama 출력 ────────────────────────────────────────────────


class LlmSuspect(BaseModel):
    key: str = Field(description="계획에 주어진 용의자 키(A~G)를 그대로")
    name: str = Field(description="한국 이름 3글자")
    role: str = Field(description="동네에 있을 법한 직업·관계")
    alibi: str = Field(description="본인이 주장하는 알리바이(한 문장)")
    secret: str = Field(description="숨기고 있는 진실(한 문장)")
    first_line: str = Field(description="브리핑에서 처음 하는 말(존댓말 한 문장)")
    knowledge: list[str] = Field(description="이 인물이 아는 사실만 3~6개. 심문 NPC 프롬프트에 들어감")


class LlmClue(BaseModel):
    id: str = Field(description="계획의 단서 id 그대로")
    text: str = Field(description="플레이어가 현장에서 얻는 단서 문장(한국어 1~2문장). 범인을 직접 말하지 말 것")


class LlmTimelineEvent(BaseModel):
    time: str = Field(pattern=r"^\d{2}:\d{2}$")
    actor_key: str | None = Field(description="A/B/C 또는 피해자·목격자면 null")
    event: str
    place_id: str


class LlmCaseText(BaseModel):
    title: str = Field(description="사건 제목(20자 이내)")
    summary: str = Field(description="브리핑 개요(3문장)")
    prologue: str = Field(description="생성 대기 화면의 프롤로그(2~3문장, 소설체)")
    target: str = Field(description="피해자 또는 피해 대상(물건·사람·가게)")
    time_window: TimeWindow
    suspects: list[LlmSuspect]
    clues: list[LlmClue]
    timeline: list[LlmTimelineEvent]
    explanation: str = Field(description="결과 화면의 진상 해설(3~4문장)")


# ── 최종 사건 JSON(명세 형식) ────────────────────────────────


class CaseSuspect(BaseModel):
    id: str
    name: str
    role: str
    means: bool
    motive: bool
    opportunity: bool
    alibi: str
    secret: str
    first_line: str
    knowledge_card: list[str]


class TimelineEvent(BaseModel):
    time: str
    actor: str | None
    event: str
    place_id: str


class CaseClue(BaseModel):
    id: str
    place_id: str
    fact: str
    contradicts: str | None = None
    requires: list[str] = []


class Solution(BaseModel):
    culprit_id: str
    key_clues: list[str]


class CaseMeta(BaseModel):
    tier: Literal["free", "paid"]
    model: str
    theme: Theme
    source: str  # 예: "MuSR murder_mystery #17 (MIT)"
    difficulty: int


class CaseJson(BaseModel):
    title: str
    summary: str
    prologue: str
    crime_place_id: str
    time_window: TimeWindow
    culprit_id: str
    suspects: list[CaseSuspect]
    timeline: list[TimelineEvent]
    clues: list[CaseClue]
    solution: Solution
    explanation: str
    meta: CaseMeta
