from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator
from review_contract import TAXONOMY, SCORE_TEXT, SEVERITY_TEXT, RUBRIC_VERSION

# Critic owns the definitions and score meanings. Never maintain a second copy.
RUBRIC: dict[str, str] = {d['name']: d['description'] for d in TAXONOMY}

class Requirement(BaseModel):
    id: str
    description: str
    kind: Literal["function","content","constraint","other"] = "other"

class Task(BaseModel):
    id: str
    goal: str
    priority: Literal["primary", "supplementary"] = "supplementary"
    expected: list[str] = Field(min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)

    @field_validator('expected')
    @classmethod
    def meaningful_expectations(cls, values):
        if any(not value.strip() for value in values):
            raise ValueError('每项预期结果必须有具体内容')
        return values

class Plan(BaseModel):
    app_summary: str
    requirements: list[Requirement] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)

class Action(BaseModel):
    kind: Literal["click","fill","select","check","uncheck","hover","scroll","press","back","wait","finish"]
    element_id: str = ""
    value: str = ""
    direction: Literal["up", "down"] = "down"
    amount: int = 550
    reason: str = ""

class Verification(BaseModel):
    status: Literal["PASS", "FAIL", "BLOCKED", "UNVERIFIED"]
    reason: str
    evidence_ids: list[str] = Field(default_factory=list)

class L1Result(BaseModel):
    winner: Literal["A", "B", "tie"]
    reason: str
    confidence: Literal["low", "medium", "high"] = "medium"

class Score(BaseModel):
    dimension: str
    applicable: Literal[True] = True
    score: int = Field(ge=1, le=5, strict=True)
    reason: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    highlight: str = ''

    @field_validator('highlight', mode='before')
    @classmethod
    def absent_highlight(cls, value):
        # Null contains no extra evidence; normalize only this optional field.
        # Five-point highlights remain mandatory in the evidence audit.
        return '' if value is None else value

    @field_validator('reason')
    @classmethod
    def meaningful_reason(cls, value):
        if not value.strip():
            raise ValueError('评分或待评估必须说明理由')
        return value

class L2Result(BaseModel):
    scores: list[Score]
    summary: str = ""
    limitations: list[str] = Field(default_factory=list)
    rubricVersion: str = RUBRIC_VERSION
    image_evidence_ids: list[str] = Field(default_factory=list)
    evidence_audit: list[dict] = Field(default_factory=list)

    @model_validator(mode='after')
    def exact_dimensions(self):
        names = [s.dimension for s in self.scores]
        if len(names) != len(RUBRIC) or set(names) != set(RUBRIC):
            raise ValueError('Judge 必须返回 Critic 定义的全部十维，名称准确且不重复')
        return self
