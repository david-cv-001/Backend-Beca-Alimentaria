from datetime import time

from sqlalchemy import Boolean, Index, Integer, String, Time, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, BaseAuditMixin, UUIDPrimaryKeyMixin
from app.modules.benefits.constants import DEFAULT_TIMEZONE


class Tenant(UUIDPrimaryKeyMixin, BaseAuditMixin, Base):
    """Cafetería. Su ``id`` es el discriminador de aislamiento del resto del sistema."""

    __tablename__ = "tenants"

    folio: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    representative: Mapped[str] = mapped_column(String(120), nullable=False)

    # Ventanas de servicio, en hora local de la cafetería (``TIME`` sin zona).
    # Las consumirá el módulo de asistencia para ubicar cada registro.
    breakfast_start: Mapped[time] = mapped_column(
        Time, nullable=False, server_default=text("'07:00'")
    )
    breakfast_end: Mapped[time] = mapped_column(
        Time, nullable=False, server_default=text("'10:00'")
    )
    lunch_start: Mapped[time] = mapped_column(Time, nullable=False, server_default=text("'13:00'"))
    lunch_end: Mapped[time] = mapped_column(Time, nullable=False, server_default=text("'16:00'"))

    # Cupo de fichas de beca alimentaria y zona horaria para el cierre de ventanas.
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    timezone: Mapped[str] = mapped_column(
        String(63), nullable=False, server_default=DEFAULT_TIMEZONE
    )

    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("TRUE"))

    __table_args__ = (
        Index("uq_tenants_folio_ci", text("lower(folio)"), unique=True),
        Index("uq_tenants_name_ci", text("lower(name)"), unique=True),
        Index("ix_tenants_active", "active"),
    )

    def __repr__(self) -> str:
        return f"<Tenant folio={self.folio!r} name={self.name!r}>"
