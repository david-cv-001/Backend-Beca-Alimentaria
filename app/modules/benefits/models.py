import uuid
from datetime import date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BaseAuditMixin, UUIDPrimaryKeyMixin
from app.modules.benefits.constants import DEFAULT_ABSENCE_LIMIT
from app.modules.tenants.models import Tenant


class BenefitPeriod(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Periodo escolar en el que se reparten las fichas de beca alimentaria."""

    __tablename__ = "benefit_periods"

    code: Mapped[str] = mapped_column(String(20), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    absence_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=str(DEFAULT_ABSENCE_LIMIT)
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("FALSE"))

    __table_args__ = (UniqueConstraint("code", name="uq_benefit_periods_code"),)

    def __repr__(self) -> str:
        return f"<BenefitPeriod code={self.code!r}>"


class TenantPeriodCapacity(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Cupo concreto de una cafetería en un periodo.

    Si no existe fila, se usa ``tenants.capacity`` como valor por defecto.
    """

    __tablename__ = "tenant_period_capacities"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    benefit_period_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("benefit_periods.id", ondelete="RESTRICT"),
        nullable=False,
    )
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "benefit_period_id", name="uq_tenant_period_capacities"),
        CheckConstraint("capacity >= 0", name="ck_tenant_period_capacities_capacity"),
    )


class StudentAssignment(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Ficha de un becario en un periodo, ligada a una cafetería.

    ``absence_count`` y ``revoked_reason`` alimentan la baja por faltas que se
    implementará con el módulo de asistencia.
    """

    __tablename__ = "student_assignments"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    benefit_period_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("benefit_periods.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="WAITLIST")
    absence_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    revoked_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)

    tenant: Mapped[Tenant] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint(
            "student_id", "benefit_period_id", name="uq_student_assignments_student_period"
        ),
        Index("ix_student_assignments_tenant_status", "tenant_id", "benefit_period_id", "status"),
        CheckConstraint(
            "status IN ('ASSIGNED', 'WAITLIST', 'RELEASED', 'REVOKED')",
            name="ck_student_assignments_status",
        ),
    )
