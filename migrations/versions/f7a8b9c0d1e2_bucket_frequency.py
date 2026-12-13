"""Add sinking-fund contribution frequency."""
from alembic import op
import sqlalchemy as sa
revision='f7a8b9c0d1e2'
down_revision='e6f7a8b9c0d1'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('money_bucket',sa.Column('contribution_frequency',sa.String(20),nullable=False,server_default='monthly'))


def downgrade():
    with op.batch_alter_table('money_bucket') as batch:
        batch.drop_column('contribution_frequency')
