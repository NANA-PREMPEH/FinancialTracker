"""Add idempotent funding references and reversal links."""
from alembic import op
import sqlalchemy as sa
revision='c0d1e2f3a4b5'
down_revision='b9c0d1e2f3a4'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('project_funding_flow',sa.Column('reference_key',sa.String(64)))
    op.add_column('project_funding_flow',sa.Column('reversal_of',sa.Integer()))
    table=sa.table('project_funding_flow',sa.column('id',sa.Integer()),sa.column('reference_key',sa.String(64)))
    for row in op.get_bind().execute(sa.select(table.c.id)):
        op.get_bind().execute(table.update().where(table.c.id==row.id).values(reference_key='legacy-'+str(row.id)))
    with op.batch_alter_table('project_funding_flow') as batch:
        batch.alter_column('reference_key',existing_type=sa.String(64),nullable=False)
        batch.create_unique_constraint('uq_project_funding_reference',['user_id','reference_key'])
        batch.create_unique_constraint('uq_project_funding_reversal',['reversal_of'])
        batch.create_foreign_key('fk_project_funding_reversal','project_funding_flow',['reversal_of'],['id'])


def downgrade():
    with op.batch_alter_table('project_funding_flow') as batch:
        batch.drop_constraint('fk_project_funding_reversal',type_='foreignkey')
        batch.drop_constraint('uq_project_funding_reversal',type_='unique')
        batch.drop_constraint('uq_project_funding_reference',type_='unique')
        batch.drop_column('reversal_of')
        batch.drop_column('reference_key')
