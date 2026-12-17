"""Connection configuration shared by FastAPI and Alembic."""
import os
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool


def database_url() -> str:
    local = Path(__file__).resolve().parent.parent / "marathon.sqlite3"
    return os.getenv("DATABASE_URL") or f"sqlite:///{local}"


def make_engine(url: str | None = None) -> Engine:
    address = make_url(url or database_url())
    if address.get_backend_name() != "sqlite":
        return create_engine(address, pool_pre_ping=True)

    options = {}
    if address.database in (None, "", ":memory:"):
        options["poolclass"] = StaticPool
    engine = create_engine(address, connect_args={"check_same_thread": False, "timeout": 15}, **options)

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.isolation_level = None
        connection.execute("PRAGMA foreign_keys=ON")

    @event.listens_for(engine, "begin")
    def begin(connection):
        # Take the writer reservation BEFORE reading the proposal and its base.
        write = connection.get_execution_options().get("plan_write", False)
        connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")

    return engine
