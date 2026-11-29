import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BaseAuditMixin, UUIDPrimaryKeyMixin
from app.modules.students.models import Student
from app.modules.tenants.models import Tenant

MEAL_TYPES = "meal_type IN ('BREAKFAST', 'LUNCH')"
ATTENDANCE_STATUSES = "status IN ('ATTENDED', 'ABSENT', 'JUSTIFIED')"
ATTENDANCE_SOURCES = "source IN ('BIOMETRIC', 'MANUAL', 'SYSTEM')"


class MealAttendance(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Hecho de negocio: asistencia, falta o justificación por comida."""

    __tablename__ = "meal_attendances"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    benefit_period_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("benefit_periods.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("student_assignments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    meal_type: Mapped[str] = mapped_column(String(20), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("verification_attempts.id", ondelete="SET NULL"),
        nullable=True,
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    justified_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    justified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    justification_note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    student: Mapped[Student] = relationship(lazy="joined")
    tenant: Mapped[Tenant] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint(
            "student_id",
            "benefit_period_id",
            "service_date",
            "meal_type",
            name="uq_meal_attendance_student_period_date_meal",
        ),
        Index(
            "ix_meal_attendances_tenant_date_meal_status",
            "tenant_id",
            "service_date",
            "meal_type",
            "status",
        ),
        Index("ix_meal_attendances_assignment_date", "assignment_id", "service_date"),
        Index(
            "ix_meal_attendances_student_period_date",
            "student_id",
            "benefit_period_id",
            "service_date",
        ),
        CheckConstraint(MEAL_TYPES, name="ck_meal_attendances_meal_type"),
        CheckConstraint(ATTENDANCE_STATUSES, name="ck_meal_attendances_status"),
        CheckConstraint(ATTENDANCE_SOURCES, name="ck_meal_attendances_source"),
        CheckConstraint(
            "(status <> 'ATTENDED') OR (checked_in_at IS NOT NULL)",
            name="ck_meal_attendances_attended_checked_in",
        ),
        CheckConstraint(
            "(status <> 'JUSTIFIED') OR (justified_at IS NOT NULL AND justified_by IS NOT NULL)",
            name="ck_meal_attendances_justified_fields",
        ),
    )


class MealWindowClosure(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Marca idempotente de que una ventana de comida ya fue cerrada."""

    __tablename__ = "meal_window_closures"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    benefit_period_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("benefit_periods.id", ondelete="RESTRICT"),
        nullable=False,
    )
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(20), nullable=False)
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("NOW()"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "benefit_period_id",
            "service_date",
            "meal_type",
            name="uq_meal_window_closures_tenant_period_date_meal",
        ),
        CheckConstraint(MEAL_TYPES, name="ck_meal_window_closures_meal_type"),
    )
