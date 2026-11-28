"""biometrics schema: face embeddings and verification attempts

Revision ID: 0002_biometrics
Revises: 0001_initial_core
Create Date: 2026-11-28

Baseline agrupado por dominio. Sustituye a las antiguas revisiones 0006 y 0007.
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0002_biometrics"
down_revision = "0001_initial_core"
branch_labels = None
depends_on = None

EMBEDDING_DIM = 128


def upgrade() -> None:
    op.create_table(
        "face_embeddings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=False),
        sa.Column("model_version", sa.String(length=50), nullable=False),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_face_embeddings"),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["students.id"],
            name="fk_face_embeddings_student_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_face_embeddings_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_face_embeddings_created_by", ondelete="SET NULL"
        ),
    )
    op.create_index(
        "ix_face_embeddings_tenant_student", "face_embeddings", ["tenant_id", "student_id"]
    )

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

    op.drop_index("ix_face_embeddings_tenant_student", table_name="face_embeddings")
    op.drop_table("face_embeddings")
