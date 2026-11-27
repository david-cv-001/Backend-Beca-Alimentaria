import uuid

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BaseAuditMixin, UUIDPrimaryKeyMixin
from app.modules.students.constants import RFID_MAX_LENGTH
from app.modules.tenants.models import Tenant


class Student(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Becario de una cafetería.

    El rostro se asocia a este registro, no a los usuarios operadores del sistema.
    """

    __tablename__ = "students"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    student_number: Mapped[str] = mapped_column(String(30), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    program_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    rfid: Mapped[str | None] = mapped_column(String(RFID_MAX_LENGTH), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("TRUE"))

    tenant: Mapped[Tenant] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint("tenant_id", "student_number", name="uq_students_tenant_number"),
        Index("ix_students_tenant_id", "tenant_id"),
        Index("ix_students_active", "active"),
        Index("ix_students_rfid", "rfid"),
    )

    def __repr__(self) -> str:
        return f"<Student student_number={self.student_number!r} tenant_id={self.tenant_id!r}>"
