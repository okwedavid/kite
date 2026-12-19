from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, NotRequired, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from typing_extensions import TypedDict


class Category(StrEnum):
    MOBILITY = "mobility"
    SAFETY = "safety"
    HEALTH = "health"
    SERVICES = "services"
    LOGISTICS = "logistics"
    OTHER = "other"


class Verification(StrEnum):
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class Precision(StrEnum):
    POINT = "point"
    AREA = "area"
    UNKNOWN = "unknown"


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Input(Model):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Page[T](Model):
    items: list[T]
    total: int
    limit: int
    offset: int


Lat = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Lon = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=80)]


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class SignalOut(Model):
    id: str
    title: str
    description: str
    category: Category
    location: str
    lat: Lat | None
    lon: Lon | None
    precision: Precision
    observed_at: datetime
    retrieved_at: datetime
    source: str
    source_url: str | None
    status: Verification
    demo: bool
    provenance: dict[str, Any]

    _dates = field_validator("observed_at", "retrieved_at")(utc)


class ReportIn(Input):
    description: Annotated[str, StringConstraints(min_length=8, max_length=2000)]
    category: Category
    location: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    observed_at: datetime
    supporting_info: Annotated[str, StringConstraints(max_length=2000)] | None = None
    lat: Lat | None = None
    lon: Lon | None = None

    @field_validator("observed_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("observed_at must include a timezone")
        return utc(value)

    @model_validator(mode="after")
    def check_coordinates(self) -> Self:
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon must be supplied together")
        return self


class ReportOut(ReportIn):
    id: str
    status: Verification
    created_at: datetime
    reviewed_at: datetime | None
    review_note: str | None

    @field_validator("observed_at", "created_at", "reviewed_at", mode="before")
    @classmethod
    def db_dates(cls, value: Any) -> Any:
        return utc(value) if isinstance(value, datetime) else value


class ReviewIn(Input):
    status: Verification
    review_note: Annotated[str, StringConstraints(max_length=1000)] | None = None


class InvestigationIn(Input):
    signal_id: Identifier


class ChatIn(Input):
    question: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    signal_id: Identifier | None = None
    brief_id: Identifier | None = None
    simulation_id: Identifier | None = None


class ChatCitation(Model):
    label: Annotated[str, StringConstraints(min_length=1, max_length=180)]
    url: str | None = None
    signal_id: str | None = None


class ChatSignalItem(TypedDict):
    id: str
    title: str
    location: NotRequired[str]
    observed_at: NotRequired[datetime]
    source: NotRequired[str]
    source_url: NotRequired[str]
    status: NotRequired[str]
    category: NotRequired[str]


class ChatSignalsBlock(TypedDict):
    type: Literal["signals"]
    title: str
    items: list[ChatSignalItem]


class ChatMarkdownBlock(TypedDict):
    type: Literal["markdown"]
    text: str


class ChatMetric(TypedDict):
    label: str
    value: str | int | float


class ChatMetricsBlock(TypedDict):
    type: Literal["metrics"]
    title: NotRequired[str]
    items: list[ChatMetric]


class ChatNoticeBlock(TypedDict):
    type: Literal["notice"]
    text: str


class ChatTableBlock(TypedDict):
    type: Literal["table"]
    title: NotRequired[str]
    headers: list[str]
    rows: list[list[str]]


ChatBlock = Annotated[
    ChatSignalsBlock | ChatMarkdownBlock | ChatMetricsBlock | ChatNoticeBlock | ChatTableBlock,
    Field(discriminator="type"),
]


class ChatOut(Model):
    answer: str
    citations: list[ChatCitation] = Field(default_factory=list, max_length=6)
    suggestions: list[str] = Field(default_factory=list, max_length=3)
    blocks: list[ChatBlock] = Field(default_factory=list)


class ConversationIn(ChatIn):
    id: Identifier


class ChatContext(TypedDict, total=False):
    signal_id: str
    brief_id: str
    simulation_id: str


class ChatMessage(Model):
    id: str
    question: str
    reply: ChatOut
    created_at: datetime
    context: ChatContext = Field(default_factory=ChatContext)

    _created = field_validator("created_at")(utc)


class ConversationOut(Model):
    messages: list[ChatMessage]


ToolName = Literal[
    "signal", "related", "weather", "infrastructure", "clusters", "anomalies", "classification"
]


CanonicalTool = Literal[
    "search_local_signals",
    "get_signal_details",
    "get_weather_context",
    "get_nearby_critical_facilities",
    "get_anomaly_analysis",
    "find_related_incidents",
    "create_intelligence_brief",
]


class Citation(Model):
    record_id: str
    source: str
    source_url: str | None = None
    observed_at: datetime | None = None
    retrieved_at: datetime | None = None
    source_family: Literal[
        "news", "community", "weather_model", "map", "derived", "synthetic", "unknown"
    ]
    role: Literal["origin", "related", "context", "derived"]
    independence: Literal["not_established", "not_applicable"]
    verification_status: Verification | None = None
    demo: bool


class Evidence(Model):
    id: str
    kind: str
    title: str
    source: str
    source_url: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    status: Literal["reported", "reviewed", "contextual", "derived", "synthetic", "unknown"] = (
        "unknown"
    )
    citation: Citation | None = None


class Trace(Model):
    tool: ToolName
    canonical_tool: CanonicalTool | None = None
    status: Literal["ok", "no_data", "degraded", "skipped"]
    evidence_ids: list[str]
    detail: str
    scope: dict[str, Any] = Field(default_factory=dict)


class Finding(Model):
    statement: str
    evidence_ids: list[str]
    status: Literal["attributed", "context_only"]


class BriefAssessment(Model):
    question: str
    verification_status: Verification
    confidence: Literal["not_assessed"] = "not_assessed"
    independent_source_count: int = 0
    source_families: list[str]
    findings: list[Finding]
    unknowns: list[str]
    recommended_actions: list[str]
    stop_reason: Literal["registry_complete", "deadline"]
    tool_call_budget: int
    tools_attempted: int
    evidence_limit: int
    classification: "ClassificationDecision | None" = None


class ClassificationDecision(Model):
    category: Category | Literal["unknown"]
    status: Literal["suggested", "abstained"]
    reason: Literal["below_threshold", "no_vocabulary", "model_unavailable", "deadline"] | None = (
        None
    )
    threshold: Annotated[float, Field(gt=0, le=1)]
    model_probability: Annotated[float, Field(ge=0, le=1)] | None
    dataset_sha256: str | None


class ClassificationOut(ClassificationDecision):
    id: str
    signal_id: str
    demo: bool
    created_at: datetime


class BriefOut(Model):
    id: str
    signal_id: str
    title: str
    category: Category
    area: str
    status: str
    demo: bool
    created_at: datetime
    summary: str
    evidence: list[Evidence]
    trace: list[Trace]
    limitations: list[str]
    assessment: BriefAssessment | None = None

    _date = field_validator("created_at")(utc)


class SimulationIn(Input):
    signal_volume: Annotated[int, Field(ge=0, le=10000)]
    rainfall_mm: Annotated[float, Field(ge=0, le=1000)]
    road_availability: Annotated[float, Field(ge=0, le=1)]
    concentration: Annotated[float, Field(ge=0, le=1)]
    radius_km: Annotated[float, Field(gt=0, le=100)]
    lat: Lat
    lon: Lon


class Scenario(Model):
    signal_volume: int
    rainfall_mm: float
    road_availability: float
    concentration: float
    index: float


class FacilityExposure(Model):
    id: str
    title: str
    lat: Lat
    lon: Lon
    distance_km: float
    relationship: Literal["inside_input_radius"] = "inside_input_radius"
    source: str
    source_url: str | None
    retrieved_at: datetime
    demo: bool
    nearby_signal_ids: list[str]
    nearby_signal_count: int


class Exposure(Model):
    status: Literal["mapped_features_found", "no_mapped_facilities", "truncated"]
    mapped_facility_count: int
    synthetic_facility_count: int
    nearby_signal_radius_km: float
    facilities: list[FacilityExposure]


class SimulationOut(Model):
    id: str
    created_at: datetime
    label: str
    baseline: Scenario
    scenario: Scenario
    delta: float
    limitations: list[str]
    radius_km: float
    lat: float
    lon: float
    baseline_signal_ids: list[str]
    exposure: Exposure


class SourceOut(Model):
    id: str
    title: str
    url: str | None
    status: str
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    error: str | None = None
    cached: bool = False
    demo: bool = False

    @field_validator("last_attempt_at", "last_success_at")
    @classmethod
    def dates(cls, value: datetime | None) -> datetime | None:
        return utc(value) if value is not None else None


class ClusterOut(Model):
    id: str
    title: str
    category: Category
    location: str
    lat: Lat
    lon: Lon
    signal_ids: list[str]
    size: int
    demo: bool


class AnomalyOut(Model):
    id: str
    category: Category
    location: str
    window_start: datetime
    count: int
    historical_windows: int
    historical_mean: float
    score: float
    demo: bool


class EvaluationOut(Model):
    status: str
    model: str = "TF-IDF + Logistic Regression"
    trained_at: datetime | None = None
    demo: bool = False
    train_size: int = 0
    test_size: int = 0
    accuracy: float | None = None
    macro_f1: float | None = None
    labels: list[str] = Field(default_factory=list)
    confusion_matrix: list[list[int]] = Field(default_factory=list)
    classification_report: dict[str, Any] = Field(default_factory=dict)
    dataset_sha256: str | None = None
    random_state: int | None = None
    ground_truth: (
        Literal["synthetic_labels_only", "user_supplied_labels_not_independently_validated"] | None
    ) = None
    split_method: str | None = None
    train_groups: int | None = None
    test_groups: int | None = None
    overlapping_groups: int | None = None
    abstention_threshold: float | None = None
    accepted_count: int | None = None
    coverage: float | None = None
    selective_accuracy: float | None = None


class IngestionOut(Model):
    job_id: str
    trigger: Literal["manual", "scheduled"]
    started_at: datetime
    finished_at: datetime
    status: Literal["ok", "degraded"]
    signals_added: int
    features_upserted: int
    sources: list[SourceOut]
