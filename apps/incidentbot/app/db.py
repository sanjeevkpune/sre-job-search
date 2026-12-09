"""Incident store. SQLite by default; PostgreSQL via DATABASE_URL in compose/Kubernetes."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


def now() -> datetime:
    return datetime.now(UTC)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; everything in this app is UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(8))           # SEV1..SEV4
    status: Mapped[str] = mapped_column(String(16), default="triggered")
    service: Mapped[str | None] = mapped_column(String(64), nullable=True)
    commander: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="alert")   # alert | manual
    group_key: Mapped[str | None] = mapped_column(String(512), nullable=True, index=True)
    alerts: Mapped[list] = mapped_column(JSON, default=list)          # alertname, runbook, dashboard
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)   # impact began
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mitigated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    events: Mapped[list[TimelineEvent]] = relationship(
        back_populates="incident", order_by="TimelineEvent.at", cascade="all, delete-orphan")

    @property
    def ref(self) -> str:
        return f"INC-{self.id:04d}"

    @property
    def is_open(self) -> bool:
        return self.status != "resolved"

    def durations(self) -> dict[str, float | None]:
        """Seconds. TTA from declaration (paging), TTM/TTR from impact start (what users felt)."""
        start, declared = aware(self.started_at), aware(self.declared_at)

        def secs(a, b):
            return round((aware(b) - a).total_seconds(), 1) if b else None

        return {
            "time_to_acknowledge_s": secs(declared, self.acknowledged_at),
            "time_to_mitigate_s": secs(start, self.mitigated_at),
            "time_to_resolve_s": secs(start, self.resolved_at),
        }

    def to_dict(self, with_events: bool = False) -> dict:
        d = {
            "id": self.id, "ref": self.ref, "title": self.title, "severity": self.severity,
            "status": self.status, "service": self.service, "commander": self.commander,
            "source": self.source, "alerts": self.alerts,
            **{k: aware(getattr(self, k)).isoformat() if getattr(self, k) else None
               for k in ("started_at", "declared_at", "acknowledged_at", "mitigated_at", "resolved_at")},
            **self.durations(),
        }
        if with_events:
            d["timeline"] = [e.to_dict() for e in self.events]
        return d


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    kind: Mapped[str] = mapped_column(String(16))     # alert | status | note | comms | role
    author: Mapped[str] = mapped_column(String(64), default="incident-bot")
    text: Mapped[str] = mapped_column(Text)

    incident: Mapped[Incident] = relationship(back_populates="events")

    def to_dict(self) -> dict:
        return {"at": aware(self.at).isoformat(), "kind": self.kind, "author": self.author, "text": self.text}


def make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url in ("sqlite://", "sqlite:///:memory:"):
            from sqlalchemy.pool import StaticPool

            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    Base.metadata.create_all(engine)
    return engine


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


def db_ok(engine) -> bool:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True
