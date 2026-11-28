"""create per-period tenant capacities

Revision ID: 0009_tenant_period_capacities
Revises: 0008_benefits_schema
Create Date: 2026-11-28

``tenants.capacity`` se mantiene como valor por defecto. Esta tabla guarda el
cupo concreto de una cafetería en un periodo cuando cambia (100, 120, 80...).
"""

import sqlalchemy as sa

from alembic import op

revision = "0009_tenant_period_capacities"
down_revision = "0008_benefits_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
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
