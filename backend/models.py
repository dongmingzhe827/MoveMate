from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, JSON,
    String, Text, UniqueConstraint, text, TypeDecorator,
)
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class UTCDateTime(TypeDecorator):
    """SQLite 会丢弃时区偏移。统一保存 UTC，保证读回的时间可比较。"""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("时间必须包含时区")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is not None and value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)


class LoginToken(Base):
    __tablename__ = "login_tokens"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class Move(Base):
    __tablename__ = "moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    budget_yuan: Mapped[int | None]
    deadline: Mapped[datetime | None] = mapped_column(UTCDateTime())
    data_version: Mapped[int] = mapped_column(default=1, server_default=text("1"))


class AgentSession(Base):
    __tablename__ = "agent_sessions"
    # 一次搬家对应一个会话，数据库负责保证一对一
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), primary_key=True)
    hermes_id: Mapped[str] = mapped_column(String(36), unique=True, default=lambda: str(uuid4()))


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 100"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[int]
    unit: Mapped[str] = mapped_column(String(4), default="件", server_default="件")


class Quote(Base):
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), index=True)
    vendor: Mapped[str] = mapped_column(String(80))
    base_yuan: Mapped[int]
    box_yuan: Mapped[int]
    floor_yuan: Mapped[int | None]
    start_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_min: Mapped[int | None]


class ToolRun(Base):
    __tablename__ = "tool_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[str] = mapped_column(String(36))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    calls: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")
    detail: Mapped[str] = mapped_column(Text, default="")
    receipts: Mapped[dict] = mapped_column(JSON, default=dict)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("plan_drafts.id"))

class PlanDraft(Base):
    __tablename__ = "plan_drafts"
    __table_args__ = (UniqueConstraint("move_id", "data_version", "quote_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), index=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"))
    data_version: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSON)


class Confirmation(Base):
    __tablename__ = "plan_confirmations"
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("plan_drafts.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class Todo(Base):
    __tablename__ = "plan_todos"
    __table_args__ = (UniqueConstraint("confirmation_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    confirmation_id: Mapped[int] = mapped_column(
        ForeignKey("plan_confirmations.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    done: Mapped[bool] = mapped_column(Boolean, default=False)

class RunEvent(Base):
    __tablename__ = "run_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("tool_runs.id"), index=True
    )
    kind: Mapped[str] = mapped_column(String(24))
    data: Mapped[dict] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=lambda: datetime.now(timezone.utc),
    )
