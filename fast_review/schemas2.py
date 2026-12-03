"""Schemas for the paper-faithful pipeline (fast_review.v2)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from judge_engine.schemas import RUBRIC, Score


class Classification(BaseModel):
    """ArtifactsBench Fig. 14: static (0) vs dynamic (1-10)."""
    interaction_class: int = Field(ge=0, le=10)
    reason: str = ""
    main_task: str = ""
    cross_view: bool = False

    @field_validator("interaction_class", mode="before")
    @classmethod
    def parse(cls, v):
        return int(str(v).strip().split("-")[0]) if v not in (None, "") else 0


class Component(BaseModel):
    name: str
    selector: str = ""
    purpose: str = ""


class Components(BaseModel):
    """DesignRepair III-B1: component list extracted from code."""
    components: list[Component] = Field(min_length=1, max_length=14)


class Finding(BaseModel):
    dimension: str
    constraint: Literal["hard", "soft"]
    severity: Literal["轻微", "中等", "严重"]
    element: str = Field(min_length=1)
    observation: str = Field(min_length=4)
    impact: str = ""
    suggestion: str = ""
    evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def lenient(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            for k in ("element", "observation", "impact", "suggestion"):
                if isinstance(data.get(k), list):
                    data[k] = "、".join(map(str, data[k]))
            sev = {"minor": "轻微", "moderate": "中等", "major": "严重", "severe": "严重", "critical": "严重"}
            if isinstance(data.get("severity"), str):
                data["severity"] = sev.get(data["severity"].lower(), data["severity"])
        return data

    @field_validator("dimension")
    @classmethod
    def known(cls, v):
        if v not in RUBRIC:
            raise ValueError(f"dimension 必须是 {list(RUBRIC)} 之一，收到 {v}")
        return v


class GroupReview(BaseModel):
    """DesignRepair III-C2: one group's individual review."""
    findings: list[Finding] = Field(default_factory=list, max_length=8)
    checked: list[str] = Field(default_factory=list)


class FinalScores(BaseModel):
    """DesignRepair III-C3 merge + ArtifactsBench checklist scoring, in one call."""
    scores: list[Score]
    keep: list[int] = Field(default_factory=list)
    summary: str = ""

    @model_validator(mode="before")
    @classmethod
    def stringify_refs(cls, data):
        # The merge prompt numbers findings, so models often cite them as integers.
        if isinstance(data, dict) and isinstance(data.get("scores"), list):
            data = dict(data)
            data["scores"] = [{**s, "evidence_ids": [str(x) for x in (s.get("evidence_ids") or [])]}
                              if isinstance(s, dict) else s for s in data["scores"]]
        return data

    @model_validator(mode="after")
    def ten(self):
        names = [s.dimension for s in self.scores]
        if len(names) != len(RUBRIC) or set(names) != set(RUBRIC):
            raise ValueError("必须返回全部十个维度，名称准确且不重复")
        return self
