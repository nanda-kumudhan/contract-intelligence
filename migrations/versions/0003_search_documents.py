"""Reconstructed document versions and PostgreSQL full-text search."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TSVECTOR
revision = '0003'
down_revision = '0002'
branch_labels = depends_on = None


def upgrade():
    op.create_table('search_document',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('ocid', sa.Text(), sa.ForeignKey('procurement_process.ocid'), nullable=False),
        sa.Column('local_id', sa.Text(), nullable=False), sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('valid_from', sa.DateTime(timezone=True), nullable=False),
        sa.Column('valid_to', sa.DateTime(timezone=True)), sa.Column('title', sa.Text(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False), sa.Column('buyer_name', sa.Text()),
        sa.Column('supplier_names', ARRAY(sa.Text()), nullable=False),
        sa.Column('categories', ARRAY(sa.Text()), nullable=False),
        sa.Column('amount', sa.Numeric()), sa.Column('currency', sa.String(3)),
        sa.Column('start_date', sa.DateTime(timezone=True)), sa.Column('end_date', sa.DateTime(timezone=True)),
        sa.Column('payload', JSONB(), nullable=False), sa.Column('evidence', JSONB(), nullable=False),
        sa.Column('release_ids', ARRAY(sa.Text()), nullable=False),
        sa.Column('content_sha256', sa.String(64), nullable=False),
        sa.Column('search_vector', TSVECTOR(), sa.Computed("to_tsvector('english', body)", persisted=True)),
        sa.UniqueConstraint('ocid', 'kind', 'local_id', 'valid_from', name='document_version_unique'),
        sa.CheckConstraint("kind IN ('contract', 'award', 'tender')", name='document_kind_valid'))
    for name, columns in [('ix_document_time', ['valid_from', 'valid_to']), ('ix_document_expiry', ['end_date']),
                          ('ix_document_value', ['currency', 'amount'])]:
        op.create_index(name, 'search_document', columns)
    op.create_index('ix_document_fts', 'search_document', ['search_vector'], postgresql_using='gin')


def downgrade():
    op.drop_table('search_document')
