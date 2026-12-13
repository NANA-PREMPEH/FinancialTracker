"""Stage bank/mobile-money statements and match their transaction lines."""
from alembic import op
import sqlalchemy as sa
revision='c3d4e5f6a7b8'
down_revision='b2c3d4e5f6a7'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('statement_import',sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),sa.Column('wallet_id',sa.Integer(),sa.ForeignKey('wallet.id'),nullable=False),
        sa.Column('filename',sa.String(200),nullable=False),sa.Column('file_hash',sa.String(64),nullable=False),
        sa.Column('opening_balance',sa.Numeric(20,2),nullable=False),sa.Column('closing_balance',sa.Numeric(20,2),nullable=False),
        sa.Column('start_date',sa.Date(),nullable=False),sa.Column('end_date',sa.Date(),nullable=False),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False),
        sa.UniqueConstraint('user_id','wallet_id','file_hash',name='uq_statement_file'))
    op.create_index('ix_statement_import_user_id','statement_import',['user_id'])
    op.create_table('statement_line',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('statement_id',sa.Integer(),sa.ForeignKey('statement_import.id'),nullable=False),
        sa.Column('date',sa.Date(),nullable=False),sa.Column('description',sa.String(300),nullable=False),sa.Column('amount',sa.Numeric(20,2),nullable=False),sa.Column('status',sa.String(20),nullable=False))
    op.create_table('statement_match',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('line_id',sa.Integer(),sa.ForeignKey('statement_line.id'),nullable=False),
        sa.Column('expense_id',sa.Integer(),sa.ForeignKey('expense.id'),nullable=False,unique=True))


def downgrade():
    op.drop_table('statement_match')
    op.drop_table('statement_line')
    op.drop_table('statement_import')
