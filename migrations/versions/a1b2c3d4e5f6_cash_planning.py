"""Add cash reservations and planning preferences."""
from alembic import op
import sqlalchemy as sa

revision = 'a1b2c3d4e5f6'
down_revision = 'f8a6b2c4d0e1'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('money_bucket',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('wallet_id',sa.Integer(),sa.ForeignKey('wallet.id'),nullable=False),
        sa.Column('project_id',sa.Integer(),sa.ForeignKey('project.id')),
        sa.Column('name',sa.String(150),nullable=False),sa.Column('purpose',sa.String(30),nullable=False),
        sa.Column('target_amount',sa.Numeric(20,2),nullable=False),sa.Column('allocated_amount',sa.Numeric(20,2),nullable=False),
        sa.Column('due_date',sa.Date()),sa.Column('archived',sa.Boolean(),nullable=False),sa.Column('created_at',sa.DateTime()))
    op.create_index('ix_money_bucket_user_id','money_bucket',['user_id'])
    op.create_table('bucket_movement',
        sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False),
        sa.Column('bucket_id',sa.Integer(),sa.ForeignKey('money_bucket.id'),nullable=False),
        sa.Column('amount',sa.Numeric(20,2),nullable=False),sa.Column('reason',sa.String(300),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False))
    op.create_index('ix_bucket_movement_user_id','bucket_movement',['user_id'])
    op.create_table('planning_preference',
        sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('user.id'),nullable=False,unique=True),
        sa.Column('eligible_wallet_ids',sa.JSON(),nullable=False),sa.Column('essential_category_ids',sa.JSON(),nullable=False),
        sa.Column('emergency_target_months',sa.Integer(),nullable=False))


def downgrade():
    op.drop_table('planning_preference')
    op.drop_table('bucket_movement')
    op.drop_table('money_bucket')
