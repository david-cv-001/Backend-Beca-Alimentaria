"""create students table

Revision ID: 0005_create_students_table
Revises: 0004_add_tenant_meal_schedules
Create Date: 2026-11-26
"""

import sqlalchemy as sa

from alembic import op

revision = "0005_create_students_table"
down_revision = "0004_add_tenant_meal_schedules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "students",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("student_number", sa.String(length=30), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_students"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_students_tenant_id", ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("tenant_id", "student_number", name="uq_students_tenant_number"),
    )
    op.create_index("ix_students_tenant_id", "students", ["tenant_id"])
    op.create_index("ix_students_active", "students", ["active"])


def downgrade() -> None:
    op.drop_index("ix_students_active", table_name="students")
    op.drop_index("ix_students_tenant_id", table_name="students")
    op.drop_table("students")
