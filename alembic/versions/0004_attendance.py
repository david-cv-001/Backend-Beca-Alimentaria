"""attendance schema: meal attendances and window closures

Revision ID: 0004_attendance
Revises: 0003_benefits
Create Date: 2026-11-29

Registra asistencias/faltas por comida y cierres idempotentes de ventana.
"""

import sqlalchemy as sa

from alembic import op

revision = "0004_attendance"
down_revision = "0003_benefits"
branch_labels = None
depends_on = None

MEAL_TYPES = "meal_type IN ('BREAKFAST', 'LUNCH')"
ATTENDANCE_STATUSES = "status IN ('ATTENDED', 'ABSENT', 'JUSTIFIED')"
ATTENDANCE_SOURCES = "source IN ('BIOMETRIC', 'MANUAL', 'SYSTEM')"


def upgrade() -> None:
    op.create_table(
        "meal_attendances",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("benefit_period_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("meal_type", sa.String(length=20), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=True),
        sa.Column("justified_by", sa.Uuid(), nullable=True),
        sa.Column("justified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("justification_note", sa.String(length=255), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_meal_attendances"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_meal_attendances_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["students.id"],
            name="fk_meal_attendances_student_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["benefit_period_id"],
            ["benefit_periods.id"],
            name="fk_meal_attendances_period_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["student_assignments.id"],
            name="fk_meal_attendances_assignment_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["verification_attempt_id"],
            ["verification_attempts.id"],
            name="fk_meal_attendances_verification_attempt_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"],
            ["users.id"],
            name="fk_meal_attendances_recorded_by",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["justified_by"],
            ["users.id"],
            name="fk_meal_attendances_justified_by",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "student_id",
            "benefit_period_id",
            "service_date",
            "meal_type",
            name="uq_meal_attendance_student_period_date_meal",
        ),
        sa.CheckConstraint(MEAL_TYPES, name="ck_meal_attendances_meal_type"),
        sa.CheckConstraint(ATTENDANCE_STATUSES, name="ck_meal_attendances_status"),
        sa.CheckConstraint(ATTENDANCE_SOURCES, name="ck_meal_attendances_source"),
        sa.CheckConstraint(
            "(status <> 'ATTENDED') OR (checked_in_at IS NOT NULL)",
            name="ck_meal_attendances_attended_checked_in",
        ),
        sa.CheckConstraint(
            "(status <> 'JUSTIFIED') OR (justified_at IS NOT NULL AND justified_by IS NOT NULL)",
            name="ck_meal_attendances_justified_fields",
        ),
    )
    op.create_index(
        "ix_meal_attendances_tenant_date_meal_status",
        "meal_attendances",
        ["tenant_id", "service_date", "meal_type", "status"],
    )
    op.create_index(
        "ix_meal_attendances_assignment_date",
        "meal_attendances",
        ["assignment_id", "service_date"],
    )
    op.create_index(
        "ix_meal_attendances_student_period_date",
        "meal_attendances",
        ["student_id", "benefit_period_id", "service_date"],
    )

    op.create_table(
        "meal_window_closures",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("benefit_period_id", sa.Uuid(), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("meal_type", sa.String(length=20), nullable=False),
        sa.Column(
            "closed_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False
        ),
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
        sa.PrimaryKeyConstraint("id", name="pk_meal_window_closures"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_meal_window_closures_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["benefit_period_id"],
            ["benefit_periods.id"],
            name="fk_meal_window_closures_period_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "benefit_period_id",
            "service_date",
            "meal_type",
            name="uq_meal_window_closures_tenant_period_date_meal",
        ),
        sa.CheckConstraint(MEAL_TYPES, name="ck_meal_window_closures_meal_type"),
    )


def downgrade() -> None:
    op.drop_table("meal_window_closures")
    op.drop_index("ix_meal_attendances_student_period_date", table_name="meal_attendances")
    op.drop_index("ix_meal_attendances_assignment_date", table_name="meal_attendances")
    op.drop_index("ix_meal_attendances_tenant_date_meal_status", table_name="meal_attendances")
    op.drop_table("meal_attendances")
