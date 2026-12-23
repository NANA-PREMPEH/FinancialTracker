"""Classify recorded contributions on their original transaction."""
from alembic import op
import sqlalchemy as sa

revision = 'e2f3a4b5c6d7'
down_revision = 'd1e2f3a4b5c6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('expense') as batch:
        batch.add_column(sa.Column('capital_role', sa.String(24)))
        batch.add_column(sa.Column('capital_pool_id', sa.Integer()))
        batch.create_foreign_key('fk_expense_capital_pool', 'equity_capital', ['capital_pool_id'], ['id'])
        batch.create_index('ix_expense_capital_pool_id', ['capital_pool_id'])


def downgrade():
    with op.batch_alter_table('expense') as batch:
        batch.drop_index('ix_expense_capital_pool_id')
        batch.drop_constraint('fk_expense_capital_pool', type_='foreignkey')
        batch.drop_column('capital_pool_id')
        batch.drop_column('capital_role')
