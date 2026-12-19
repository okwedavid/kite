import asyncio
import hashlib
import logging
import secrets
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, delete, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .agent import EvidenceChanged, investigate
from .analytics import (
    ANALYSIS_LIMIT,
    EVENT,
    LOCATED,
    anomaly_windows,
    bounded_signals,
    clusters,
    map_collection,
    record_anomalies,
    simulate,
)
from .body_limit import BodyLimit
from .chat import (
    answer_chat,
    chat_message,
    chat_stream,
    conversation_history,
    conversation_key,
    persist_conversation_turn,
)
from .config import Settings
from .db import (
    Brief,
    BriefAnalysis,
    BriefReference,
    ClassificationResult,
    Database,
    RateLimit,
    Report,
    Signal,
    published_signal,
)
from .fixtures import seed
from .map_snapshot import load_map_snapshot
from .ml import evaluation
from .schemas import (
    AnomalyOut,
    BriefOut,
    Category,
    ChatIn,
    ChatOut,
    ClusterOut,
    ConversationIn,
    ConversationOut,
    EvaluationOut,
    Identifier,
    IngestionOut,
    InvestigationIn,
    Model,
    Page,
    Precision,
    ReportIn,
    ReportOut,
    ReviewIn,
    SignalOut,
    SimulationIn,
    SimulationOut,
    SourceOut,
    Verification,
    utc,
)
from .sources import Ingestor

logger = logging.getLogger(__name__)


class Pagination:
    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    ):
        self.limit = limit
        self.offset = offset


Paging = Annotated[Pagination, Depends()]


def page[T](items: Sequence[T], paging: Pagination) -> Page[T]:
    return Page(
        items=list(items[paging.offset : paging.offset + paging.limit]),
        total=len(items),
        limit=paging.limit,
        offset=paging.offset,
    )


def db_page[O: Model](
    session: Session, statement: Select[Any], schema: type[O], paging: Pagination
) -> Page[O]:
    total = (
        session.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    )
    rows = session.scalars(statement.offset(paging.offset).limit(paging.limit))
    return Page(
        items=[schema.model_validate(row) for row in rows],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


def normalized(value: str) -> str:
    return " ".join(value.casefold().split())


def create_app(
    settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None
) -> FastAPI:
    config = settings or Settings.from_env()
    db = Database(config.database_url)
    ingestion = Ingestor(db, config, transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db.create()
        if config.regional_sources:
            with db.session() as session:
                load_map_snapshot(session, config)
                session.commit()
        if config.demo:
            with db.session() as session:
                session.execute(text("BEGIN IMMEDIATE"))
                seed(session)
        stop = asyncio.Event()

        async def scheduler() -> None:
            while not stop.is_set():
                try:
                    await asyncio.to_thread(ingestion.run, "scheduled")
                except Exception:
                    logger.exception("Scheduled ingestion failed")
                try:
                    await asyncio.wait_for(stop.wait(), timeout=config.ingestion_interval)
                except TimeoutError:
                    pass

        task = asyncio.create_task(scheduler()) if config.ingestion_interval else None
        try:
            yield
        finally:
            stop.set()
            if task:
                await task
            db.engine.dispose()

    application = FastAPI(title="KITE API", version="1.0.0", lifespan=lifespan)
    application.add_middleware(BodyLimit, limit=config.max_body_bytes)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[s.strip() for s in config.cors_origins.split(",") if s.strip()],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Authorization", "X-Admin-Token"],
        expose_headers=[
            "X-KITE-Analysis-Status",
            "X-KITE-Analysis-Status-Live",
            "X-KITE-Analysis-Status-Demo",
            "Retry-After",
        ],
    )
    router = APIRouter(prefix="/api/v1")

    def get_session() -> Iterator[Session]:
        with db.session() as session:
            yield session

    Conn = Annotated[Session, Depends(get_session)]

    def admin(
        authorization: Annotated[str | None, Header()] = None,
        x_admin_token: Annotated[str | None, Header()] = None,
    ) -> None:
        if not config.admin_token.strip():
            raise HTTPException(503, "Administrative actions are disabled")
        bearer = (authorization or "").split(" ", 1)
        token = bearer[1] if len(bearer) == 2 and bearer[0].lower() == "bearer" else x_admin_token
        if not token or not secrets.compare_digest(token.encode(), config.admin_token.encode()):
            raise HTTPException(
                401, "Invalid admin credentials", headers={"WWW-Authenticate": "Bearer"}
            )

    @router.get("/health")
    def health() -> dict[str, str | bool]:
        return {"status": "ok", "demo": config.demo}

    @router.get("/ready")
    def ready(session: Conn) -> dict[str, str | bool]:
        try:
            session.execute(select(Signal.id).limit(1))
        except SQLAlchemyError as exc:
            raise HTTPException(503, "Database is not ready") from exc
        sources = [s for s in ingestion.statuses(session) if s.status != "available"]
        return {
            "status": "ready",
            "demo": config.demo,
            "sources_status": "ok" if all(s.status == "ok" for s in sources) else "degraded",
        }

    @router.get("/sources")
    def get_sources(session: Conn, paging: Paging) -> Page[SourceOut]:
        return page(ingestion.statuses(session), paging)

    @router.post("/chat")
    def post_chat(payload: ChatIn, session: Conn) -> ChatOut:
        try:
            session.execute(text("BEGIN"))
            return answer_chat(
                session, payload, demo=config.demo, sources=lambda: ingestion.statuses(session)
            )
        except SQLAlchemyError as exc:
            raise HTTPException(503, "Stored evidence is temporarily unavailable") from exc

    def browser_key(authorization: Annotated[str | None, Header()] = None) -> str:
        return conversation_key(authorization, config.admin_token)

    Browser = Annotated[str, Depends(browser_key)]

    @router.get("/conversation")
    def get_conversation(key: Browser, response: Response, session: Conn) -> ConversationOut:
        response.headers["Cache-Control"] = "no-store"
        try:
            return conversation_history(session, key, demo=config.demo)
        except SQLAlchemyError as exc:
            raise HTTPException(503, "Conversation history is temporarily unavailable") from exc

    @router.post("/conversation", response_class=StreamingResponse)
    def post_conversation(payload: ConversationIn, key: Browser) -> StreamingResponse:
        try:
            with db.session() as session:
                message = persist_conversation_turn(
                    session,
                    key,
                    payload,
                    demo=config.demo,
                    sources=lambda: ingestion.statuses(session),
                )
        except HTTPException as exc:
            return chat_stream(error=str(exc.detail))
        except SQLAlchemyError:
            return chat_stream(error="Conversation history is temporarily unavailable")
        return chat_stream(message=message)

    @router.post("/chat/stream", response_class=StreamingResponse)
    def post_chat_stream(payload: ChatIn) -> StreamingResponse:
        try:
            with db.session() as session:
                reply = post_chat(payload, session)
        except HTTPException as exc:
            return chat_stream(error=str(exc.detail))
        return chat_stream(message=chat_message(str(uuid4()), payload, reply))

    @router.get("/signals")
    def get_signals(
        session: Conn,
        paging: Paging,
        q: Annotated[str | None, Query(max_length=200)] = None,
        category: Category | None = None,
        location: Annotated[str | None, Query(max_length=160)] = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> Page[SignalOut]:
        if since and until and utc(since) > utc(until):
            raise HTTPException(422, "since must not be later than until")
        query = (
            select(Signal).where(published_signal()).order_by(Signal.observed_at.desc(), Signal.id)
        )
        if not config.demo:
            query = query.where(Signal.demo.is_(False))
        if q and q.strip():
            term = q.strip()
            query = query.where(
                or_(
                    Signal.title.icontains(term, autoescape=True),
                    Signal.description.icontains(term, autoescape=True),
                )
            )
        if category:
            query = query.where(Signal.category == category)
        if location and location.strip():
            query = query.where(Signal.location.icontains(location.strip(), autoescape=True))
        if since:
            query = query.where(Signal.observed_at >= utc(since))
        if until:
            query = query.where(Signal.observed_at <= utc(until))
        return db_page(session, query, SignalOut, paging)

    def find_signal(session: Session, identifier: str) -> Signal:
        signal = session.scalar(select(Signal).where(Signal.id == identifier, published_signal()))
        if signal is None or (signal.demo and not config.demo):
            raise HTTPException(404, "Signal not found")
        return signal

    @router.get("/signals/{id}")
    def get_signal(id: Identifier, session: Conn) -> SignalOut:
        return SignalOut.model_validate(find_signal(session, id))

    @router.get("/reports")
    def list_reports(session: Conn, paging: Paging) -> Page[ReportOut]:
        return db_page(
            session, select(Report).order_by(Report.created_at.desc(), Report.id), ReportOut, paging
        )

    @router.post("/reports", status_code=201)
    def submit_report(
        payload: ReportIn, request: Request, response: Response, session: Conn
    ) -> ReportOut:
        now = datetime.now(UTC)
        if payload.observed_at > now + timedelta(minutes=5):
            raise HTTPException(422, "observed_at is in the future")
        peer = request.client.host if request.client else "unknown"
        key = hashlib.sha256(peer.encode()).hexdigest()
        fingerprint = hashlib.sha256(
            str(
                (
                    normalized(payload.description),
                    normalized(payload.location),
                    payload.category.value,
                )
            ).encode()
        ).hexdigest()
        session.execute(text("BEGIN IMMEDIATE"))
        session.execute(delete(RateLimit).where(RateLimit.expires_at <= now))
        row = session.get(RateLimit, key)
        if row and row.count >= config.report_limit:
            retry = max(1, int((utc(row.expires_at) - now).total_seconds()) + 1)
            raise HTTPException(
                429, "Report submission limit reached", headers={"Retry-After": str(retry)}
            )
        if row:
            row.count += 1
        else:
            session.add(
                RateLimit(
                    key=key,
                    count=1,
                    expires_at=now + timedelta(seconds=config.report_window_seconds),
                )
            )
        existing = session.scalar(select(Report).where(Report.fingerprint == fingerprint))
        if existing is not None:
            session.commit()
            response.status_code = 200
            return ReportOut.model_validate(existing)
        report = Report(
            id=uuid4().hex,
            **payload.model_dump(),
            created_at=now,
            status=Verification.UNVERIFIED,
            fingerprint=fingerprint,
        )
        session.add(report)
        session.commit()
        return ReportOut.model_validate(report)

    @router.patch("/reports/{id}", dependencies=[Depends(admin)])
    def review_report(id: Identifier, payload: ReviewIn, session: Conn) -> ReportOut:
        session.execute(text("BEGIN IMMEDIATE"))
        report = session.get(Report, id)
        if report is None:
            raise HTTPException(404, "Report not found")
        if report.status == Verification.REJECTED and payload.status != Verification.REJECTED:
            raise HTTPException(409, "A rejected report cannot be promoted or reopened")
        now = datetime.now(UTC)
        report.status, report.reviewed_at, report.review_note = (
            payload.status,
            now,
            payload.review_note,
        )
        signal_id = f"report-{id}"
        if payload.status == Verification.VERIFIED:
            session.merge(
                Signal(
                    id=signal_id,
                    title=report.description[:140],
                    description=report.description,
                    category=report.category,
                    location=report.location,
                    lat=report.lat,
                    lon=report.lon,
                    precision=Precision.POINT if report.lat is not None else Precision.UNKNOWN,
                    observed_at=report.observed_at,
                    retrieved_at=now,
                    source="community",
                    source_url=None,
                    status=Verification.VERIFIED,
                    demo=False,
                    provenance={"report_id": id, "reviewed_at": now.isoformat()},
                )
            )
        else:
            was_published = session.get(Signal, signal_id) is not None
            session.execute(delete(Signal).where(Signal.id == signal_id))
            session.execute(
                delete(ClassificationResult).where(ClassificationResult.signal_id == signal_id)
            )
            affected = or_(
                Brief.signal_id == signal_id,
                Brief.id.in_(
                    select(BriefReference.brief_id).where(
                        BriefReference.signal_id == signal_id,
                    )
                ),
            )
            if was_published:
                affected = or_(
                    affected,
                    Brief.demo.is_(False)
                    & ~select(BriefAnalysis.brief_id)
                    .where(
                        BriefAnalysis.brief_id == Brief.id,
                    )
                    .exists(),
                )
            session.execute(
                delete(Brief).where(affected).execution_options(synchronize_session=False)
            )
        session.commit()
        return ReportOut.model_validate(report)

    @router.get("/clusters")
    def get_clusters(session: Conn, paging: Paging) -> Page[ClusterOut]:
        now = datetime.now(UTC)
        items = []
        for mode in (False, True) if config.demo else (False,):
            signals = bounded_signals(
                session, mode, now - timedelta(hours=48), now, *LOCATED, EVENT
            )
            items.extend(clusters(signals))
        return page(sorted(items, key=lambda item: (-item.size, item.id)), paging)

    @router.get("/anomalies")
    def get_anomalies(session: Conn, paging: Paging, response: Response) -> Page[AnomalyOut]:
        now = datetime.now(UTC)
        end = now.replace(minute=0, second=0, microsecond=0)
        items: list[AnomalyOut] = []
        statuses = {"Live": "insufficient_data", "Demo": "disabled"}
        for mode in (False, True) if config.demo else (False,):
            lane = "Demo" if mode else "Live"
            signals = bounded_signals(
                session,
                mode,
                end - timedelta(days=31),
                end,
                EVENT,
                Signal.observed_at < end,
                limit=ANALYSIS_LIMIT + 1,
            )
            if len(signals) > ANALYSIS_LIMIT:
                statuses[lane] = "truncated"
                continue
            found, groups = anomaly_windows(signals, end)
            items.extend(found)
            statuses[lane] = "ok" if groups else "insufficient_data"
        response.headers["X-KITE-Analysis-Status"] = next(
            status
            for status in ("truncated", "ok", "insufficient_data")
            if status in statuses.values()
        )
        for lane, status in statuses.items():
            response.headers[f"X-KITE-Analysis-Status-{lane}"] = status
        record_anomalies(session, items, now)
        session.commit()
        return page(sorted(items, key=lambda item: (item.score, item.id)), paging)

    @router.get("/models/evaluation")
    def get_evaluation(session: Conn) -> EvaluationOut:
        return evaluation(session, config.demo)

    @router.post("/investigations")
    def post_investigation(payload: InvestigationIn, session: Conn) -> BriefOut:
        session.execute(text("BEGIN"))
        try:
            return BriefOut.model_validate(
                investigate(
                    session,
                    find_signal(session, payload.signal_id),
                    threshold=config.classification_threshold,
                )
            )
        except EvidenceChanged as exc:
            raise HTTPException(
                409, "Evidence changed during investigation; retry with a published signal"
            ) from exc

    @router.get("/briefs")
    def list_briefs(session: Conn, paging: Paging) -> Page[BriefOut]:
        query = select(Brief).order_by(Brief.created_at.desc(), Brief.id)
        if not config.demo:
            query = query.where(Brief.demo.is_(False))
        return db_page(session, query, BriefOut, paging)

    @router.get("/briefs/{id}")
    def get_brief(id: Identifier, session: Conn) -> BriefOut:
        brief = session.get(Brief, id)
        if brief is None or (brief.demo and not config.demo):
            raise HTTPException(404, "Brief not found")
        return BriefOut.model_validate(brief)

    @router.post("/simulations")
    def post_simulation(payload: SimulationIn, session: Conn) -> SimulationOut:
        return simulate(session, payload, datetime.now(UTC), demo=config.demo)

    @router.get("/map")
    def get_map(session: Conn) -> dict[str, Any]:
        return map_collection(session, config.demo, datetime.now(UTC))

    @router.post("/ingestion", dependencies=[Depends(admin)])
    def post_ingestion() -> IngestionOut:
        result = ingestion.run()
        if result is None:
            raise HTTPException(409, "Ingestion already running")
        return result

    application.include_router(router)
    return application


app = create_app()
