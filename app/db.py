"""Schema (SQLAlchemy Core). Postgres in production, SQLite for quick local tests."""
import json
from sqlalchemy import (JSON, Boolean, Column, Float, Index, Integer, MetaData, String, Table, Text,
                        UniqueConstraint, event, text)
from sqlalchemy.ext.asyncio import create_async_engine
from .clock import ts
from .config import settings

md = MetaData()

tenants = Table("tenants", md,
    Column("id", String, primary_key=True),          # keyed hash of the TMS key
    Column("key_enc", Text, nullable=False),         # encrypted, needed after a restart
    Column("is_pilot", Boolean, default=False), Column("last_sync", Float), Column("sync_error", Text),
    Column("sync_page", Integer, default=1), Column("created", Float))

shipments = Table("shipments", md,
    Column("tenant_id", String, primary_key=True), Column("awb", String, primary_key=True),
    Column("ndr_id", String), Column("brand", String), Column("reason", String), Column("remark", Text),
    Column("attempt_no", Integer), Column("attempted_at", Float), Column("payment_mode", String),
    Column("cod_amount", Float), Column("customer", JSON), Column("address", JSON), Column("items", JSON),
    Column("ndr_status", String), Column("updated", Float))

conversations = Table("conversations", md,
    Column("id", String, primary_key=True), Column("tenant_id", String, index=True), Column("awb", String, index=True),
    Column("ndr_id", String), Column("brand", String), Column("reason", String), Column("phone_hash", String, index=True),
    Column("lang", String), Column("status", String, index=True), Column("draft", JSON), Column("outcome", JSON),
    Column("takeover", Boolean, default=False), Column("takeover_by", String),
    Column("needs_ops", Boolean, default=False), Column("ops_reason", String),
    Column("customer_replied", Boolean, default=False),
    Column("reminder_due", Float, index=True), Column("reminder_sent", Float),
    Column("escalate_due", Float, index=True), Column("contacted_at", Float), Column("resolved_at", Float),
    Column("created", Float), Column("updated", Float))

messages = Table("messages", md,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("conv_id", String, index=True),
    Column("sender", String), Column("text", Text), Column("client_id", String), Column("created", Float),
    UniqueConstraint("conv_id", "client_id", name="uq_client_msg"))

events = Table("events", md,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("tenant_id", String), Column("awb", String),
    Column("conv_id", String), Column("type", String), Column("actor", String), Column("detail", JSON), Column("created", Float),
    Index("ix_events_ship", "tenant_id", "awb"))

writes = Table("writes", md,
    Column("key", String, primary_key=True),         # doubles as the TMS Idempotency-Key
    Column("tenant_id", String), Column("awb", String), Column("conv_id", String, index=True), Column("kind", String),
    Column("slot_key", String, unique=True),         # makes a second reschedule impossible at DB level
    Column("payload", JSON), Column("state", String, index=True), Column("attempts", Integer, default=0),
    Column("next_at", Float), Column("last_error", Text), Column("confirmed_via", String),
    Column("created", Float), Column("confirmed_at", Float))

optouts = Table("optouts", md,
    Column("tenant_id", String, primary_key=True), Column("phone_hash", String, primary_key=True), Column("created", Float))

brand_config = Table("brand_config", md,
    Column("brand", String, primary_key=True), Column("config", JSON), Column("updated", Float), Column("updated_by", String))

llm_usage = Table("llm_usage", md,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("conv_id", String), Column("tokens_in", Integer),
    Column("tokens_out", Integer), Column("inr", Float), Column("ms", Float), Column("ok", Boolean), Column("created", Float))

calls = Table("calls", md,
    Column("id", String, primary_key=True), Column("conv_id", String, unique=True), Column("provider_id", String),
    Column("status", String), Column("created", Float), Column("updated", Float))

_engine = None


def engine():
    global _engine
    if _engine is None:
        kw = {"pool_pre_ping": True} if "postgres" in settings.database_url else {"connect_args": {"timeout": 30}}
        _engine = create_async_engine(settings.database_url, **kw)
        if "sqlite" in settings.database_url:
            @event.listens_for(_engine.sync_engine, "connect")
            def _wal(c, _):
                c.execute("PRAGMA journal_mode=WAL")
    return _engine


async def reset_engine():
    global _engine
    if _engine is not None:
        await _engine.dispose()
    _engine = None


def upsert(table):
    if "postgres" in settings.database_url:
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert(table)


async def init():
    async with engine().begin() as c:
        await c.run_sync(md.create_all)
        # The timeline is append-only in the database itself, not just by convention.
        if "postgres" in settings.database_url:
            await c.execute(text("""CREATE OR REPLACE FUNCTION events_append_only() RETURNS trigger AS $$
                BEGIN RAISE EXCEPTION 'events is append-only'; END $$ LANGUAGE plpgsql"""))
            await c.execute(text("DROP TRIGGER IF EXISTS events_no_change ON events"))
            await c.execute(text("""CREATE TRIGGER events_no_change BEFORE UPDATE OR DELETE ON events
                FOR EACH ROW EXECUTE FUNCTION events_append_only()"""))
        else:
            for op in ("UPDATE", "DELETE"):
                await c.execute(text(f"""CREATE TRIGGER IF NOT EXISTS events_no_{op.lower()} BEFORE {op} ON events
                    BEGIN SELECT RAISE(ABORT, 'events is append-only'); END"""))


async def one(q):
    async with engine().connect() as c:
        r = (await c.execute(q)).mappings().first()
        return dict(r) if r else None


async def rows(q):
    async with engine().connect() as c:
        return [dict(r) for r in (await c.execute(q)).mappings().all()]


async def run(q):
    async with engine().begin() as c:
        return (await c.execute(q)).rowcount


async def add_event(tenant_id, awb, type_, actor="system", conv_id=None, **detail):
    await run(events.insert().values(tenant_id=tenant_id, awb=awb, conv_id=conv_id, type=type_, actor=actor,
                                     detail=json.loads(json.dumps(detail, default=str)), created=ts()))
