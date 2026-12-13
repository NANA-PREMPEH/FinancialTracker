"""Add document categories and private attachment evidence."""
from alembic import op
import sqlalchemy as sa
revision='d1e2f3a4b5c6'
down_revision='c0d1e2f3a4b5'
branch_labels=None
depends_on=None


def upgrade():
    with op.batch_alter_table('trade_document') as batch:
        batch.add_column(sa.Column('category_id',sa.Integer()))
        batch.create_foreign_key('fk_trade_document_category','category',['category_id'],['id'])
        batch.add_column(sa.Column('attachment_path',sa.String(255)))
        batch.add_column(sa.Column('attachment_name',sa.String(150)))
        batch.add_column(sa.Column('attachment_sha256',sa.String(64)))


def downgrade():
    with op.batch_alter_table('trade_document') as batch:
        batch.drop_constraint('fk_trade_document_category',type_='foreignkey')
        for name in ('attachment_sha256','attachment_name','attachment_path','category_id'):
            batch.drop_column(name)
