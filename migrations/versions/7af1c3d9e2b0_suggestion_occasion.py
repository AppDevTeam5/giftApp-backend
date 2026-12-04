"""Store the occasion used for a Gemini gift suggestion."""

from alembic import op
import sqlalchemy as sa

revision = "7af1c3d9e2b0"
down_revision = "0ffef6646dfd"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("suggestion", sa.Column("occasion", sa.String(), nullable=True))


def downgrade():
    with op.batch_alter_table("suggestion") as batch:
        batch.drop_column("occasion")
