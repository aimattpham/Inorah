"""Create the initial pgvector chunks schema.

Revision ID: 0001_initial_schema
Revises:
"""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "chunks",
        sa.Column("chunk_id", sa.String(512), primary_key=True),
        sa.Column("source", sa.String(512), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
    )
    op.create_index("ix_chunks_source", "chunks", ["source"])


def downgrade() -> None:
    op.drop_index("ix_chunks_source", table_name="chunks")
    op.drop_table("chunks")
    # The vector extension can be shared by other tables and is retained.
