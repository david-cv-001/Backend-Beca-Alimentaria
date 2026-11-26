"""create face embeddings table

Revision ID: 0006_face_embeddings
Revises: 0005_create_students_table
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0006_face_embeddings"
down_revision = "0005_create_students_table"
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


def downgrade() -> None:
    op.drop_index("ix_face_embeddings_tenant_student", table_name="face_embeddings")
    op.drop_table("face_embeddings")
