"""Allow a configurable password minimum alongside the organization view."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

VIEW = "key='organization_view' AND value IN ('flat','hierarchical')"


def upgrade():
    with op.batch_alter_table("app_settings") as batch:
        batch.drop_constraint("view_setting", type_="check")
        batch.create_check_constraint(
            "valid_setting",
            f"({VIEW}) OR (key='password_min_length' AND "
            "CAST(value AS INTEGER) BETWEEN 5 AND 128 AND "
            "CAST(CAST(value AS INTEGER) AS TEXT)=value)",
        )


def downgrade():
    op.execute("DELETE FROM app_settings WHERE key='password_min_length'")
    with op.batch_alter_table("app_settings") as batch:
        batch.drop_constraint("valid_setting", type_="check")
        batch.create_check_constraint("view_setting", VIEW)
