"""Keep gift batches with different questionnaire answers separate."""

from alembic import op
import sqlalchemy as sa

revision = "d4c7b092fa81"
down_revision = "7af1c3d9e2b0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("suggestion", sa.Column("request_key", sa.String(64), nullable=True))


def downgrade():
    with op.batch_alter_table("suggestion") as batch:
        batch.drop_column("request_key")
