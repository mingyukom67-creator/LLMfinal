from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Request(StrictModel):
    category: Literal["도난", "실종", "사기", "협박편지", "훼손", "살인"] = "도난"
    location: str = Field(default="해온 기록관", min_length=2, max_length=60)
    suspects: int = Field(default=4, ge=3, le=5)
    difficulty: Literal["쉬움", "보통", "어려움"] = "보통"
    style: Literal["차분한 정통 추리", "긴장감 있는 미스터리", "따뜻한 지역 미스터리"] = "차분한 정통 추리"
    seed: int = Field(default=42, ge=0, le=2147483647)

    @field_validator("location")
    @classmethod
    def clean_location(cls, value):
        value = value.strip()
        if len(value) < 2 or any(ord(c) < 32 for c in value):
            raise ValueError("장소는 제어문자 없이 두 글자 이상 입력하세요.")
        return value


class Narrative(StrictModel):
    title: str = Field(min_length=3, max_length=60)
    opening: str = Field(min_length=80, max_length=900)
    briefing: str = Field(min_length=30, max_length=500)


class Suspect(StrictModel):
    id: str
    name: str
    role: str
    statement: str
    suspicious: str


class Clue(StrictModel):
    id: str
    title: str
    location: str
    text: str
    requires: list[str] = Field(default_factory=list)


class PlayerCase(StrictModel):
    id: str
    category: str
    location: str
    difficulty: str
    title: str
    opening: str
    briefing: str
    established_facts: list[str]
    suspects: list[Suspect]
    clues: list[Clue]
    timeline: list[dict[str, str]]
    questions: list[str]
    starting_hints: list[str] = Field(default_factory=list)


class Solution(StrictModel):
    culprit_id: str
    motive: str
    decisive_clue_ids: list[str]
    reasoning: list[str]
    red_herring_resolution: str
    ending: str


class CaseBundle(StrictModel):
    player: PlayerCase
    solution: Solution
    hints: list[str]
    metadata: dict
