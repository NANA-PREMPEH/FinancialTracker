"""Add invoices, supplier bills, and allocated payments."""
from alembic import op
import sqlalchemy as sa
revision='b2c3d4e5f6a7'
down_revision='a1b2c3d4e5f6'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('trade_document',sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('project_id',sa.Integer(),sa.ForeignKey('project.id')),
        sa.Column('kind',sa.String(20),nullable=False),sa.Column('number',sa.String(50),nullable=False),
        sa.Column('counterparty',sa.String(200),nullable=False),sa.Column('currency',sa.String(10),nullable=False),
        sa.Column('reporting_rate',sa.Numeric(24,10),nullable=False),sa.Column('issue_date',sa.Date(),nullable=False),
        sa.Column('due_date',sa.Date(),nullable=False),sa.Column('status',sa.String(20),nullable=False),
        sa.Column('notes',sa.Text()),sa.Column('created_at',sa.DateTime(),nullable=False),
        sa.UniqueConstraint('user_id','number',name='uq_trade_document_owner_number'))
    op.create_index('ix_trade_document_user_id','trade_document',['user_id'])
    op.create_table('trade_line',sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('document_id',sa.Integer(),sa.ForeignKey('trade_document.id'),nullable=False),
        sa.Column('description',sa.String(300),nullable=False),sa.Column('quantity',sa.Numeric(16,4),nullable=False),sa.Column('unit_price',sa.Numeric(20,2),nullable=False))
    op.create_table('trade_payment',sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('document_id',sa.Integer(),sa.ForeignKey('trade_document.id'),nullable=False),
        sa.Column('expense_id',sa.Integer(),sa.ForeignKey('expense.id'),nullable=False,unique=True),
        sa.Column('amount',sa.Numeric(20,2),nullable=False),sa.Column('date',sa.Date(),nullable=False),sa.Column('idempotency_key',sa.String(64),nullable=False),
        sa.UniqueConstraint('user_id','idempotency_key',name='uq_trade_payment_idempotency'))
    op.create_index('ix_trade_payment_user_id','trade_payment',['user_id'])


def downgrade():
    op.drop_table('trade_payment')
    op.drop_table('trade_line')
    op.drop_table('trade_document')
