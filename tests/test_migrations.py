"""Offline migration graph and PostgreSQL DDL smoke tests."""
from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.db import Base, normalize_database_url

ROOT = Path(__file__).resolve().parents[1]


def config(output=None):
    cfg = Config(str(ROOT / "alembic.ini"), output_buffer=output)
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    return cfg


def test_initial_migration_graph_matches_model():
    scripts = ScriptDirectory.from_config(config())
    assert scripts.get_heads() == ["0001_initial_schema"]
    assert scripts.get_base() == "0001_initial_schema"
    revision = scripts.get_revision("head")
    assert revision.down_revision is None
    assert set(Base.metadata.tables) == {"chunks"}


def test_postgres_upgrade_and_downgrade_compile_offline(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    up = StringIO()
    command.upgrade(config(up), "head", sql=True)
    sql = up.getvalue()
    for expected in ("CREATE EXTENSION IF NOT EXISTS vector", "CREATE TABLE chunks",
                     "VECTOR(384)", "CREATE INDEX ix_chunks_source"):
        assert expected in sql
    down = StringIO()
    command.downgrade(config(down), "0001_initial_schema:base", sql=True)
    assert "DROP TABLE chunks" in down.getvalue()
    assert "DROP EXTENSION" not in down.getvalue()


def test_cloud_database_urls_use_psycopg():
    for prefix in ("postgres://", "postgresql://"):
        assert normalize_database_url(prefix + "host/db") == "postgresql+psycopg://host/db"
    assert normalize_database_url("sqlite://") == "sqlite://"
