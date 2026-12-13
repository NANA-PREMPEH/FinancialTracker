"""Add project category budgets and warning thresholds."""
from alembic import op
import sqlalchemy as sa
revision='e6f7a8b9c0d1'
down_revision='d5e6f7a8b9c0'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('project_budget_line',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('project_id',sa.Integer(),sa.ForeignKey('project.id'),nullable=False),sa.Column('category_id',sa.Integer(),sa.ForeignKey('category.id'),nullable=False),
        sa.Column('amount',sa.Numeric(20,2),nullable=False),sa.Column('warning_percent',sa.Integer(),nullable=False),sa.Column('is_overhead',sa.Boolean(),nullable=False),
        sa.UniqueConstraint('project_id','category_id',name='uq_project_budget_category'))
    op.create_index('ix_project_budget_line_user_id','project_budget_line',['user_id'])


def downgrade():
    op.drop_table('project_budget_line')
