"""Rank people by level while preserving free-text titles."""

from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

DEFAULT = "3b7b3fa8489241c29667b646b6ab4fa7"
LEVELS = [
    ("40f37dac6a514f1b86d7fc8dbadf75da", "مدیرعامل"),
    ("5511a24f4b3e4b0c94633a2af61bf36d", "معاون"),
    ("4447f721474a447bb352bcb54ccab314", "مدیر"),
    ("13ae09f2250a4066b967ea3ff8b4783e", "رئیس"),
    ("375e31ba28644f55b023ddf20a027f3b", "سرپرست"),
    ("1fe4996502d343c2ba23461290332fac", "کارشناس ارشد"),
    (DEFAULT, "کارشناس"),
    ("597185571d9e42b59f1dc72249abc8e9", "تکنسین"),
    ("55c00db00a85451085947cd4938b69e9", "کارمند"),
    ("b094c1925e424008a46cbfdcec198ace", "اپراتور"),
]


def rebuild_people(change):
    # SQLite batch recreation drops triggers. Preserve the guards from 0001.
    triggers = (
        op.get_bind()
        .exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name='people'"
        )
        .scalars()
        .all()
    )
    with op.batch_alter_table("people", recreate="always") as batch:
        change(batch)
    for sql in triggers:
        op.get_bind().exec_driver_sql(sql)


def upgrade():
    levels = op.create_table(
        "job_levels",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.Unicode(100), nullable=False, unique=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.CheckConstraint("trim(name) <> '' AND sort_order >= 0", name="valid_level"),
    )
    op.bulk_insert(
        levels,
        [
            {"id": UUID(key), "name": name, "sort_order": i * 10}
            for i, (key, name) in enumerate(LEVELS, 1)
        ],
    )

    def change(batch):
        batch.alter_column("title", existing_type=sa.Unicode(150), nullable=True)
        batch.add_column(
            sa.Column("level_id", sa.Uuid(), nullable=False, server_default=DEFAULT)
        )
        batch.create_foreign_key("fk_people_level", "job_levels", ["level_id"], ["id"])
        batch.create_index("ix_people_level_id", ["level_id"])

    rebuild_people(change)


def downgrade():
    op.execute("""UPDATE people SET title=(SELECT name FROM job_levels WHERE id=people.level_id)
                  WHERE title IS NULL""")

    def change(batch):
        batch.drop_index("ix_people_level_id")
        batch.drop_constraint("fk_people_level", type_="foreignkey")
        batch.drop_column("level_id")
        batch.alter_column("title", existing_type=sa.Unicode(150), nullable=False)

    rebuild_people(change)
    op.drop_table("job_levels")
