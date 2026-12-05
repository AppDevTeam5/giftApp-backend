"""Link a planned gift to the suggestion it came from."""

from alembic import op
import sqlalchemy as sa

revision = "a905e73b16c2"
down_revision = "e8a1c4d92b17"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("gift") as batch:
        batch.add_column(sa.Column("source_suggestion_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_gift_source_suggestion", "suggestion", ["source_suggestion_id"], ["id"],
            ondelete="SET NULL",
        )
        batch.create_unique_constraint("uq_gift_source_suggestion", ["source_suggestion_id"])


def downgrade():
    with op.batch_alter_table("gift") as batch:
        batch.drop_constraint("uq_gift_source_suggestion", type_="unique")
        batch.drop_constraint("fk_gift_source_suggestion", type_="foreignkey")
        batch.drop_column("source_suggestion_id")
