"""Store the recovered principal portion of a mixed expense in wallet currency."""
from alembic import op
import sqlalchemy as sa

revision = 'a86c04d3ef12'
down_revision = 'f4a2d8c9b7e1'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('expense', sa.Column('capital_reused_amount', sa.Numeric(20, 2)))


def downgrade():
    with op.batch_alter_table('expense') as batch:
        batch.drop_column('capital_reused_amount')
