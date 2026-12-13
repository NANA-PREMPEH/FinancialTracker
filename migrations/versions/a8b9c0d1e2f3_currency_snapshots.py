"""Capture transaction rates and wallet revaluation snapshots."""
from alembic import op
import sqlalchemy as sa
revision='a8b9c0d1e2f3'
down_revision='f7a8b9c0d1e2'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('expense',sa.Column('reporting_rate',sa.Numeric(24,10)))
    op.add_column('expense',sa.Column('wallet_exchange_rate',sa.Numeric(24,10)))
    op.add_column('expense',sa.Column('rate_date',sa.DateTime()))
    op.add_column('expense',sa.Column('rate_source',sa.String(30)))
    op.create_table('wallet_valuation',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('wallet_id',sa.Integer(),sa.ForeignKey('wallet.id'),nullable=False),sa.Column('recorded_at',sa.DateTime(),nullable=False),
        sa.Column('units',sa.Numeric(20,2),nullable=False),sa.Column('currency',sa.String(10),nullable=False),sa.Column('rate',sa.Numeric(24,10),nullable=False),
        sa.Column('rate_date',sa.DateTime(),nullable=False),sa.Column('reporting_value',sa.Numeric(24,2),nullable=False))
    op.create_index('ix_wallet_valuation_user_id','wallet_valuation',['user_id'])


def downgrade():
    op.drop_table('wallet_valuation')
    with op.batch_alter_table('expense') as batch:
        for name in ('rate_source','rate_date','wallet_exchange_rate','reporting_rate'):
            batch.drop_column(name)
