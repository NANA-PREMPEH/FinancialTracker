"""Add explicit classification decisions and financial period controls."""
from alembic import op
import sqlalchemy as sa

revision = 'f8a6b2c4d0e1'
down_revision = 'e7a3c5d9f2b4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('financial_period',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('closed_at', sa.DateTime()), sa.Column('reason', sa.Text()),
        sa.UniqueConstraint('user_id', 'year', 'month', name='uq_financial_period_owner_month'))
    op.create_index('ix_financial_period_user_id', 'financial_period', ['user_id'])
    op.create_table('transaction_classification',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
        sa.Column('expense_id', sa.Integer(), sa.ForeignKey('expense.id'), nullable=False, unique=True),
        sa.Column('scope', sa.String(20), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(), nullable=False))
    op.create_index('ix_transaction_classification_user_id', 'transaction_classification', ['user_id'])


def downgrade():
    op.drop_table('transaction_classification')
    op.drop_table('financial_period')
