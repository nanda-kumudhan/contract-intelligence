"""Pinned CPU model embeddings; exact vector search for a small local corpus."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
revision = '0004'
down_revision = '0003'
branch_labels = depends_on = None


def upgrade():
    op.execute('CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public')
    op.create_table('document_embedding',
        sa.Column('document_id', sa.String(64), sa.ForeignKey('search_document.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('model_name', sa.Text(), nullable=False), sa.Column('model_revision', sa.Text(), nullable=False),
        sa.Column('content_sha256', sa.String(64), nullable=False),
        sa.Column('embedding', Vector(384), nullable=False))


def downgrade():
    op.drop_table('document_embedding')
