"""Public request and response models. None of them has a field for original identifiers."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SampleRequest(Strict):
    dataset: Literal["sample", "demo"] = "sample"


class QueryRequest(Strict):
    family: Literal["kidney", "medication", "biology"] | None = None
    medication: str | None = Field(None, max_length=60)
    condition: str | None = Field(None, max_length=16)
    text: str | None = Field(None, max_length=300)


class DecisionRequest(Strict):
    decision: Literal["LINK", "KEEP_SEPARATE"]


class ExportRequest(Strict):
    cohort: Literal["all", "kidney"] = "all"
    condition: Literal["T2DM", "HTN", "CKD"] | None = None
    medication: str | None = Field(None, max_length=60)
    age_band: str | None = Field(None, max_length=10)
    include_notes: bool = False
    exclude_refs: list[str] = Field(default_factory=list, max_length=2000)


class ResetRequest(Strict):
    confirm: Literal[True]


class Health(BaseModel):
    status: str
    synthetic_data: bool = True


class RunStarted(BaseModel):
    run_id: int


class Stage(BaseModel):
    name: str
    description: str
    status: str
    processed: int
    total: int
    failures: int
    duration_ms: float | None
    log: list[str]


class RunView(BaseModel):
    id: int
    trigger: str
    status: str
    started_at: str
    finished_at: str | None
    error: str | None
    summary: dict[str, Any]
    stages: list[Stage]


class NodeView(BaseModel):
    id: str
    type: str
    label: str
    props: dict[str, Any]
    is_new: bool = False


class EdgeView(BaseModel):
    id: str
    source: str
    target: str
    type: str
    label: str
    props: dict[str, Any]
    is_new: bool = False


class GraphView(BaseModel):
    nodes: list[NodeView]
    edges: list[EdgeView]
    truncated: int = 0


class NodeDetail(BaseModel):
    node: NodeView
    related: list[dict[str, Any]]
    related_total: int
    source_refs: list[str]


class Summary(BaseModel):
    loaded: bool
    counts: dict[str, int]
    quality: dict[str, Any] | None
    deidentification: dict[str, Any]
    pending_reviews: int
    latest_run: int | None
    running: bool


class ExportPreview(BaseModel):
    metadata: dict[str, Any]
    data_dictionary: list[dict[str, Any]]
    sample: dict[str, list[dict[str, Any]]]
    findings: list[dict[str, Any]]
    blocked: bool
