"""benefits schema: periods, assignments and per-period capacity overrides

Revision ID: 0003_benefits
Revises: 0002_biometrics
Create Date: 2026-11-28

Baseline agrupado por dominio. Sustituye a las antiguas revisiones 0008 y 0009.
`tenants.capacity` sigue siendo el cupo por defecto; `tenant_period_capacities`
guarda el override de cada cafetería en cada periodo.
"""

import sqlalchemy as sa

from alembic import op

revision = "0003_benefits"
down_revision = "0002_biometrics"
branch_labels = None
depends_on = None

ASSIGNMENT_STATUSES = "status IN ('ASSIGNED', 'WAITLIST', 'RELEASED', 'REVOKED')"


def upgrade() -> None:
    op.create_table(
        "benefit_periods",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("total_slots", sa.Integer(), nullable=False),
        sa.Column("absence_limit", sa.Integer(), server_default="6", nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("FALSE"), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name="pk_benefit_periods"),
        sa.UniqueConstraint("code", name="uq_benefit_periods_code"),
    )

    op.create_table(
        "student_assignments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("benefit_period_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="WAITLIST", nullable=False),
        sa.Column("absence_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("revoked_reason", sa.String(length=50), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_student_assignments"),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["students.id"],
            name="fk_student_assignments_student_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_student_assignments_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["benefit_period_id"],
            ["benefit_periods.id"],
            name="fk_student_assignments_period_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "student_id", "benefit_period_id", name="uq_student_assignments_student_period"
        ),
        sa.CheckConstraint(ASSIGNMENT_STATUSES, name="ck_student_assignments_status"),
    )
    op.create_index(
        "ix_student_assignments_tenant_status",
        "student_assignments",
        ["tenant_id", "benefit_period_id", "status"],
    )

    op.create_table(
        "tenant_period_capacities",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("benefit_period_id", sa.Uuid(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name="pk_tenant_period_capacities"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_period_capacities_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["benefit_period_id"],
            ["benefit_periods.id"],
            name="fk_tenant_period_capacities_period_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "benefit_period_id", name="uq_tenant_period_capacities"),
        sa.CheckConstraint("capacity >= 0", name="ck_tenant_period_capacities_capacity"),
    )


def downgrade() -> None:
    op.drop_table("tenant_period_capacities")

    op.drop_index("ix_student_assignments_tenant_status", table_name="student_assignments")
    op.drop_table("student_assignments")

    op.drop_table("benefit_periods")
