"""Store the owner-funded portion of a mixed expense in wallet currency."""
from alembic import op
import sqlalchemy as sa

revision = 'f4a2d8c9b7e1'
down_revision = 'e2f3a4b5c6d7'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('expense', sa.Column('capital_top_up_amount', sa.Numeric(20, 2)))


def downgrade():
    with op.batch_alter_table('expense') as batch:
        batch.drop_column('capital_top_up_amount')
