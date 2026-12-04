"""Days feed, wishlist kinds, and plan together."""

from alembic import op
import sqlalchemy as sa

revision = "e8a1c4d92b17"
down_revision = "d4c7b092fa81"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("person") as batch:
        batch.add_column(sa.Column("color", sa.String(), nullable=True))
        batch.add_column(sa.Column("image_url", sa.String(), nullable=True))
        batch.add_column(
            sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("gift") as batch:
        batch.add_column(sa.Column("image_url", sa.String(), nullable=True))
    with op.batch_alter_table("wishlist_item") as batch:
        batch.add_column(
            sa.Column("kind", sa.String(), nullable=False, server_default="gift")
        )
        batch.add_column(sa.Column("image_url", sa.String(), nullable=True))
        batch.add_column(
            sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("event") as batch:
        batch.add_column(sa.Column("color", sa.String(), nullable=True))
        batch.add_column(sa.Column("image_url", sa.String(), nullable=True))
        batch.add_column(
            sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("honoree_user_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("join_code", sa.String(), nullable=True))
        batch.create_foreign_key("fk_event_honoree", "user", ["honoree_user_id"], ["id"])
        batch.create_unique_constraint("uq_event_join_code", ["join_code"])
    with op.batch_alter_table("invitation") as batch:
        batch.add_column(
            sa.Column("role", sa.String(), nullable=False, server_default="guest")
        )
    with op.batch_alter_table("special_day") as batch:
        batch.add_column(sa.Column("count_type", sa.String(), nullable=True))
        batch.add_column(sa.Column("color", sa.String(), nullable=True))
        batch.add_column(sa.Column("image_url", sa.String(), nullable=True))
        batch.add_column(sa.Column("reminder_days_before", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("person_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("event_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_special_day_person", "person", ["person_id"], ["id"])
        batch.create_foreign_key(
            "fk_special_day_event", "event", ["event_id"], ["id"], ondelete="SET NULL"
        )
    op.execute(
        "UPDATE special_day SET count_type = 'yearly' WHERE recurring = 1"
    )
    op.execute(
        "UPDATE special_day SET count_type = 'countdown' WHERE count_type IS NULL"
    )
    op.create_table(
        "milestone",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("special_day_id", sa.Integer(), nullable=False),
        sa.Column("day_number", sa.Integer(), nullable=False),
        sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("custom", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["special_day_id"], ["special_day.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("special_day_id", "day_number", name="unique_milestone"),
    )
    op.create_table(
        "checklist_item",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("special_day_id", sa.Integer(), nullable=True),
        sa.Column("person_id", sa.Integer(), nullable=True),
        sa.Column("event_id", sa.Integer(), nullable=True),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["special_day_id"], ["special_day.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["person_id"], ["person.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["event_id"], ["event.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "event_task",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("assignee_id", sa.Integer(), nullable=True),
        sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["event.id"]),
        sa.ForeignKeyConstraint(["assignee_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "vote_option",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["event.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "vote",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("option_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["option_id"], ["vote_option.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("option_id", "user_id", name="unique_vote"),
    )
    op.create_table(
        "event_moment",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["event.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("event_moment")
    op.drop_table("vote")
    op.drop_table("vote_option")
    op.drop_table("event_task")
    op.drop_table("checklist_item")
    op.drop_table("milestone")
    with op.batch_alter_table("special_day") as batch:
        batch.drop_constraint("fk_special_day_event", type_="foreignkey")
        batch.drop_constraint("fk_special_day_person", type_="foreignkey")
        batch.drop_column("event_id")
        batch.drop_column("person_id")
        batch.drop_column("pinned")
        batch.drop_column("reminder_days_before")
        batch.drop_column("image_url")
        batch.drop_column("color")
        batch.drop_column("count_type")
    with op.batch_alter_table("invitation") as batch:
        batch.drop_column("role")
    with op.batch_alter_table("event") as batch:
        batch.drop_constraint("uq_event_join_code", type_="unique")
        batch.drop_constraint("fk_event_honoree", type_="foreignkey")
        batch.drop_column("join_code")
        batch.drop_column("honoree_user_id")
        batch.drop_column("pinned")
        batch.drop_column("image_url")
        batch.drop_column("color")
    with op.batch_alter_table("wishlist_item") as batch:
        batch.drop_column("done")
        batch.drop_column("image_url")
        batch.drop_column("kind")
    with op.batch_alter_table("gift") as batch:
        batch.drop_column("image_url")
    with op.batch_alter_table("person") as batch:
        batch.drop_column("pinned")
        batch.drop_column("image_url")
        batch.drop_column("color")
