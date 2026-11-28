"""initial core schema: extensions, tenants, users and students

Revision ID: 0001_initial_core
Revises:
Create Date: 2026-11-28

Baseline agrupado por dominio. Sustituye a las antiguas revisiones 0001-0005 y
a las columnas de `students` que antes estaban en 0008.
"""

import sqlalchemy as sa

from alembic import op

revision = "0001_initial_core"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # pgcrypto aporta gen_random_uuid(); vector se usa en biometría.
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("folio", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("representative", sa.String(length=120), nullable=False),
        sa.Column("breakfast_start", sa.Time(), server_default=sa.text("'07:00'"), nullable=False),
        sa.Column("breakfast_end", sa.Time(), server_default=sa.text("'10:00'"), nullable=False),
        sa.Column("lunch_start", sa.Time(), server_default=sa.text("'13:00'"), nullable=False),
        sa.Column("lunch_end", sa.Time(), server_default=sa.text("'16:00'"), nullable=False),
        sa.Column("capacity", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "timezone", sa.String(length=63), server_default="America/Mexico_City", nullable=False
        ),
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
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
    )
    # Unicidad sin distinguir mayúsculas: la garantiza la base, no la aplicación.
    op.execute("CREATE UNIQUE INDEX uq_tenants_folio_ci ON tenants (lower(folio))")
    op.execute("CREATE UNIQUE INDEX uq_tenants_name_ci ON tenants (lower(name))")
    op.create_index("ix_tenants_active", "tenants", ["active"])

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("username", sa.String(length=30), nullable=False),
        sa.Column("email", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=15), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_users_tenant_id", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("role IN ('SUPERADMIN', 'ADMIN', 'CHECKER')", name="ck_users_role"),
        sa.CheckConstraint(
            "(role = 'SUPERADMIN' AND tenant_id IS NULL) "
            "OR (role IN ('ADMIN', 'CHECKER') AND tenant_id IS NOT NULL)",
            name="ck_users_tenant_by_role",
        ),
    )
    op.execute("CREATE UNIQUE INDEX uq_users_username_ci ON users (lower(username))")
    op.execute("CREATE UNIQUE INDEX uq_users_email_ci ON users (lower(email))")
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_active", "users", ["active"])

    op.create_table(
        "students",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("student_number", sa.String(length=30), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("program_code", sa.String(length=10), nullable=True),
        sa.Column("rfid", sa.String(length=64), nullable=True),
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
    op.create_index("ix_students_rfid", "students", ["rfid"])


def downgrade() -> None:
    op.drop_index("ix_students_rfid", table_name="students")
    op.drop_index("ix_students_active", table_name="students")
    op.drop_index("ix_students_tenant_id", table_name="students")
    op.drop_table("students")

    op.drop_index("ix_users_active", table_name="users")
    op.drop_index("ix_users_role", table_name="users")
    op.drop_index("ix_users_tenant_id", table_name="users")
    op.drop_table("users")

    op.drop_index("ix_tenants_active", table_name="tenants")
    op.drop_table("tenants")

    op.execute("DROP EXTENSION IF EXISTS vector")
    op.execute("DROP EXTENSION IF EXISTS pgcrypto")
