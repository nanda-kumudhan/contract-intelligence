"""Derived supplier associations, separate from immutable observations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0002'
down_revision = '0001'
branch_labels = depends_on = None


def upgrade():
    op.create_table('supplier_entity',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column('company_number', sa.String(8), nullable=False, unique=True),
        sa.Column('verified', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    op.create_table('supplier_alias',
        sa.Column('release_pk', sa.BigInteger(), primary_key=True),
        sa.Column('party_id', sa.Text(), primary_key=True),
        sa.Column('entity_id', sa.BigInteger(), sa.ForeignKey('supplier_entity.id')),
        sa.Column('original_name', sa.Text()), sa.Column('method', sa.Text(), nullable=False),
        sa.Column('evidence', JSONB(), nullable=False),
        sa.ForeignKeyConstraint(['release_pk', 'party_id'], ['party.release_pk', 'party.local_id']))
    op.create_index('ix_alias_entity', 'supplier_alias', ['entity_id'])


def downgrade():
    op.drop_table('supplier_alias')
    op.drop_table('supplier_entity')
