from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from judge_engine.schemas import RUBRIC, Score

Route = Literal["code", "render", "interact"]
SEVERITY = Literal["轻微", "中等", "严重", ""]


class CheckItem(BaseModel):
    id: str
    dimension: str
    check: str = Field(min_length=4)
    route: Route
    why_route: str = ""

    @field_validator("dimension")
    @classmethod
    def known(cls, v):
        if v not in RUBRIC:
            raise ValueError(f"dimension 必须是以下名称之一：{list(RUBRIC)}，收到 {v}")
        return v


class InteractTask(BaseModel):
    id: str
    goal: str
    expected: list[str] = Field(min_length=1, max_length=6)
    item_ids: list[str] = Field(min_length=1)


class Checklist(BaseModel):
    app_summary: str
    requirements: list[str] = Field(default_factory=list)
    items: list[CheckItem] = Field(min_length=10, max_length=36)
    tasks: list[InteractTask] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def coverage(self):
        missing = set(RUBRIC) - {i.dimension for i in self.items}
        if missing:
            raise ValueError("每个维度至少一条检查项，缺少：" + "、".join(sorted(missing)))
        ids = [i.id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("检查项 id 重复")
        interact = {i.id for i in self.items if i.route == "interact"}
        covered = {x for t in self.tasks for x in t.item_ids}
        if interact - covered:
            raise ValueError("以下 interact 检查项没有被任何 task 覆盖：" + "、".join(sorted(interact - covered)))
        if covered - set(ids):
            raise ValueError("task.item_ids 引用了不存在的检查项：" + "、".join(sorted(covered - set(ids))))
        return self


class Verdict(BaseModel):
    item_id: str
    status: Literal["PASS", "FAIL", "UNSURE"]
    observation: str = Field(min_length=2)
    severity: SEVERITY = ""
    element: str = ""
    suggestion: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    escalate: bool = False

    @model_validator(mode="before")
    @classmethod
    def accept_id_alias(cls, data):
        # Checklist items carry "id"; models often echo that key instead of item_id.
        if isinstance(data, dict) and "item_id" not in data and "id" in data:
            data = {**data, "item_id": data["id"]}
            data.pop("id", None)
        if isinstance(data, dict):
            # Models sometimes list several selectors/suggestions; keep them, as text.
            for key in ("element", "suggestion", "observation"):
                if isinstance(data.get(key), list):
                    data = {**data, key: "、".join(str(x) for x in data[key])}
        return data

    @model_validator(mode="after")
    def fail_has_severity(self):
        if self.status == "FAIL" and not self.severity:
            raise ValueError(f"{self.item_id} 为 FAIL 时必须给出 severity（轻微/中等/严重）")
        return self


class Verdicts(BaseModel):
    verdicts: list[Verdict]


class Issue(BaseModel):
    dimension: str
    severity: Literal["轻微", "中等", "严重"]
    element: str
    observation: str
    impact: str
    suggestion: str
    evidence_ids: list[str] = Field(default_factory=list)
    item_ids: list[str] = Field(default_factory=list)

    @field_validator("dimension")
    @classmethod
    def known(cls, v):
        if v not in RUBRIC:
            raise ValueError(f"issue.dimension 必须是 {list(RUBRIC)} 之一")
        return v


class FinalReview(BaseModel):
    scores: list[Score]
    issues: list[Issue] = Field(default_factory=list)
    summary: str = ""
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def contract(self):
        names = [s.dimension for s in self.scores]
        if len(names) != len(RUBRIC) or set(names) != set(RUBRIC):
            raise ValueError("必须返回全部十个维度，名称准确且不重复")
        with_issue = {i.dimension for i in self.issues}
        bad = [s.dimension for s in self.scores if s.score <= 3 and s.dimension not in with_issue]
        if bad:
            raise ValueError("1–3 分的维度必须至少有一条同维度 issue：" + "、".join(bad))
        no_hl = [s.dimension for s in self.scores if s.score == 5 and not s.highlight.strip()]
        if no_hl:
            raise ValueError("5 分必须写明 highlight 亮点：" + "、".join(no_hl))
        return self
