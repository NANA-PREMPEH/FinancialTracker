"""Link project funding movements to transactions, equity, and liabilities."""
from alembic import op
import sqlalchemy as sa
revision='b9c0d1e2f3a4'
down_revision='a8b9c0d1e2f3'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('project_funding_flow',sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),sa.Column('project_id',sa.Integer(),sa.ForeignKey('project.id'),nullable=False),
        sa.Column('wallet_id',sa.Integer(),sa.ForeignKey('wallet.id'),nullable=False),sa.Column('counter_wallet_id',sa.Integer(),sa.ForeignKey('wallet.id')),
        sa.Column('kind',sa.String(30),nullable=False),sa.Column('mode',sa.String(20),nullable=False),sa.Column('amount',sa.Numeric(20,2),nullable=False),
        sa.Column('currency',sa.String(10),nullable=False),sa.Column('reporting_rate',sa.Numeric(24,10),nullable=False),sa.Column('date',sa.DateTime(),nullable=False),
        sa.Column('counterparty',sa.String(150)),sa.Column('description',sa.String(300),nullable=False),
        sa.Column('expense_id',sa.Integer(),sa.ForeignKey('expense.id'),nullable=False,unique=True),sa.Column('counter_expense_id',sa.Integer(),sa.ForeignKey('expense.id'),unique=True),
        sa.Column('equity_transaction_id',sa.Integer(),sa.ForeignKey('equity_transaction.id'),unique=True),sa.Column('capital_allocation_id',sa.Integer(),sa.ForeignKey('capital_allocation.id'),unique=True),
        sa.Column('creditor_id',sa.Integer(),sa.ForeignKey('creditor.id')))
    op.create_index('ix_project_funding_flow_user_id','project_funding_flow',['user_id'])


def downgrade():
    op.drop_table('project_funding_flow')
