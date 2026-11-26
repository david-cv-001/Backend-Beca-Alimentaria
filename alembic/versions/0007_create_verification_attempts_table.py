"""create verification attempts table

Revision ID: 0007_verification_attempts
Revises: 0006_face_embeddings
Create Date: 2026-11-26
"""

import sqlalchemy as sa

from alembic import op

revision = "0007_verification_attempts"
down_revision = "0006_face_embeddings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verification_attempts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=True),
        sa.Column("checker_id", sa.Uuid(), nullable=False),
        sa.Column("result", sa.String(length=20), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=True),
        sa.Column("liveness_score", sa.Float(), nullable=True),
        sa.Column("model_version", sa.String(length=50), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_verification_attempts"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_verification_attempts_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["students.id"],
            name="fk_verification_attempts_student_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["checker_id"],
            ["users.id"],
            name="fk_verification_attempts_checker_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "result IN ('MATCH', 'NO_MATCH', 'NO_FACE', 'LIVENESS_FAILED', 'ERROR')",
            name="ck_verification_attempts_result",
        ),
    )
    op.create_index(
        "ix_verification_attempts_tenant_created",
        "verification_attempts",
        ["tenant_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_verification_attempts_tenant_created", table_name="verification_attempts")
    op.drop_table("verification_attempts")
