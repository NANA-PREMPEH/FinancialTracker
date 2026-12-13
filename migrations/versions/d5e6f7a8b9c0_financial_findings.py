"""Track reviewed findings and saved financial report configurations."""
from alembic import op
import sqlalchemy as sa
revision='d5e6f7a8b9c0'
down_revision='c3d4e5f6a7b8'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('financial_finding_state',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('finding_key',sa.String(150),nullable=False),sa.Column('status',sa.String(20),nullable=False),sa.Column('reason',sa.String(500),nullable=False),sa.Column('updated_at',sa.DateTime(),nullable=False),
        sa.UniqueConstraint('user_id','finding_key',name='uq_financial_finding_state'))
    op.create_index('ix_financial_finding_state_user_id','financial_finding_state',['user_id'])
    op.create_table('saved_financial_report',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('name',sa.String(150),nullable=False),sa.Column('filters',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False))
    op.create_index('ix_saved_financial_report_user_id','saved_financial_report',['user_id'])


def downgrade():
    op.drop_table('saved_financial_report')
    op.drop_table('financial_finding_state')
