from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    and_,
    create_engine,
    event,
    func,
    or_,
    select,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import ColumnElement


class Base(DeclarativeBase):
    pass


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (Index("ix_signal_demo_observed", "demo", "observed_at"),)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), index=True)
    location: Mapped[str] = mapped_column(String(160), index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    precision: Mapped[str] = mapped_column(String(16))
    observed_at: Mapped[datetime] = mapped_column(DateTime)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(30))
    source_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    demo: Mapped[bool]
    provenance: Mapped[dict[str, Any]] = mapped_column(JSON)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(160))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    observed_at: Mapped[datetime] = mapped_column(DateTime)
    supporting_info: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[str] = mapped_column(String(16))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str | None] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)


def published_signal() -> ColumnElement[bool]:
    return and_(
        Signal.status != "REJECTED",
        or_(
            Signal.source != "community",
            and_(
                Signal.status == "VERIFIED",
                Signal.id.like("report-%"),
                select(Report.id)
                .where(Report.id == func.substr(Signal.id, 8), Report.status == "VERIFIED")
                .exists(),
            ),
        ),
    )


class MapFeature(Base):
    __tablename__ = "map_features"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(12))
    precision: Mapped[str] = mapped_column(String(16))
    location: Mapped[str] = mapped_column(String(160))
    geometry: Mapped[dict[str, Any]] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(30))
    source_url: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime)
    demo: Mapped[bool] = mapped_column(index=True)


class SourceState(Base):
    __tablename__ = "source_state"
    id: Mapped[str] = mapped_column(String(30), primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)
    cached: Mapped[bool] = mapped_column(default=False)


class CacheEntry(Base):
    __tablename__ = "source_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Brief(Base):
    __tablename__ = "briefs"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    signal_id: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(320))
    category: Mapped[str] = mapped_column(String(20))
    area: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    summary: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    trace: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    limitations: Mapped[list[str]] = mapped_column(JSON)
    demo: Mapped[bool] = mapped_column(index=True)
    analysis_record: Mapped["BriefAnalysis | None"] = relationship(lazy="selectin")

    @property
    def assessment(self) -> dict[str, Any] | None:
        return self.analysis_record.assessment if self.analysis_record else None


class BriefAnalysis(Base):
    __tablename__ = "brief_analyses"
    brief_id: Mapped[str] = mapped_column(
        ForeignKey("briefs.id", ondelete="CASCADE"), primary_key=True
    )
    assessment: Mapped[dict[str, Any]] = mapped_column(JSON)


class BriefReference(Base):
    __tablename__ = "brief_signal_references"
    brief_id: Mapped[str] = mapped_column(
        ForeignKey("briefs.id", ondelete="CASCADE"), primary_key=True
    )
    signal_id: Mapped[str] = mapped_column(String(80), primary_key=True, index=True)


class AnomalyRecord(Base):
    __tablename__ = "anomaly_results"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime, index=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime)
    demo: Mapped[bool] = mapped_column(index=True)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), index=True)
    area: Mapped[str] = mapped_column(String(160))
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class ClassificationResult(Base):
    __tablename__ = "classification_results"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    signal_id: Mapped[str] = mapped_column(String(80), index=True)
    demo: Mapped[bool] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    report: Mapped[dict[str, Any]] = mapped_column(JSON)
    artifact: Mapped[str] = mapped_column(Text)


class RateLimit(Base):
    __tablename__ = "report_rate_limits"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    count: Mapped[int]


class Conversation(Base):
    __tablename__ = "conversations"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    sequence: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(ForeignKey("conversations.token_hash"))
    client_id: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    demo: Mapped[bool]
    message: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    __table_args__ = (
        UniqueConstraint("token_hash", "client_id"),
        Index("ix_conversation_history", token_hash, sequence, sqlite_where=message.is_not(None)),
    )


class Database:
    def __init__(self, url: str):
        if not url.startswith("sqlite:"):
            raise ValueError("KITE_DATABASE_URL must use sqlite")
        if url in {"sqlite://", "sqlite:///:memory:"}:
            self.engine = create_engine(
                url, connect_args={"check_same_thread": False}, poolclass=StaticPool
            )
        else:
            self.engine = create_engine(url, connect_args={"timeout": 10})

        @event.listens_for(self.engine, "connect")
        def configure(connection: Any, _: Any) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self.factory = sessionmaker(self.engine, expire_on_commit=False)

    def create(self) -> None:
        Base.metadata.create_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self.factory() as session:
            yield session
