from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.modules.attendance.models import MealAttendance, MealWindowClosure
from app.modules.benefits.models import StudentAssignment


class AttendanceRepository:
    """Acceso a asistencias y cierres de ventana."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_by_id(self, attendance_id: UUID) -> MealAttendance | None:
        stmt = (
            select(MealAttendance)
            .options(joinedload(MealAttendance.student))
            .where(MealAttendance.id == attendance_id)
        )
        return await self.session.scalar(stmt)

    async def find_for_meal(
        self, student_id: UUID, benefit_period_id: UUID, service_date: date, meal_type: str
    ) -> MealAttendance | None:
        stmt = (
            select(MealAttendance)
            .options(joinedload(MealAttendance.student))
            .where(
                MealAttendance.student_id == student_id,
                MealAttendance.benefit_period_id == benefit_period_id,
                MealAttendance.service_date == service_date,
                MealAttendance.meal_type == meal_type,
            )
        )
        return await self.session.scalar(stmt)

    async def list_for_tenant(
        self,
        *,
        tenant_id: UUID,
        service_date: date | None = None,
        meal_type: str | None = None,
        status: str | None = None,
        student_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[MealAttendance]:
        stmt = self._list_stmt(
            tenant_id=tenant_id,
            service_date=service_date,
            meal_type=meal_type,
            status=status,
            student_id=student_id,
        )
        stmt = stmt.order_by(MealAttendance.service_date.desc(), MealAttendance.created_at.desc())
        return list(await self.session.scalars(stmt.offset(offset).limit(limit)))

    async def count_for_tenant(
        self,
        *,
        tenant_id: UUID,
        service_date: date | None = None,
        meal_type: str | None = None,
        status: str | None = None,
        student_id: UUID | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(MealAttendance)
        stmt = self._apply_filters(
            stmt,
            tenant_id=tenant_id,
            service_date=service_date,
            meal_type=meal_type,
            status=status,
            student_id=student_id,
        )
        return await self.session.scalar(stmt) or 0

    def _list_stmt(self, **filters: Any) -> Select[tuple[MealAttendance]]:
        stmt = select(MealAttendance).options(joinedload(MealAttendance.student))
        return self._apply_filters(stmt, **filters)

    @staticmethod
    def _apply_filters(
        stmt: Select[Any],
        *,
        tenant_id: UUID,
        service_date: date | None,
        meal_type: str | None,
        status: str | None,
        student_id: UUID | None,
    ) -> Select[Any]:
        stmt = stmt.where(MealAttendance.tenant_id == tenant_id)
        if service_date is not None:
            stmt = stmt.where(MealAttendance.service_date == service_date)
        if meal_type is not None:
            stmt = stmt.where(MealAttendance.meal_type == meal_type)
        if status is not None:
            stmt = stmt.where(MealAttendance.status == status)
        if student_id is not None:
            stmt = stmt.where(MealAttendance.student_id == student_id)
        return stmt

    async def add(self, attendance: MealAttendance) -> MealAttendance:
        self.session.add(attendance)
        await self.session.flush()
        return attendance

    async def get_closure(
        self, tenant_id: UUID, benefit_period_id: UUID, service_date: date, meal_type: str
    ) -> MealWindowClosure | None:
        stmt = select(MealWindowClosure).where(
            MealWindowClosure.tenant_id == tenant_id,
            MealWindowClosure.benefit_period_id == benefit_period_id,
            MealWindowClosure.service_date == service_date,
            MealWindowClosure.meal_type == meal_type,
        )
        return await self.session.scalar(stmt)

    async def add_closure(self, closure: MealWindowClosure) -> MealWindowClosure:
        self.session.add(closure)
        await self.session.flush()
        return closure

    async def assigned_without_attendance(
        self, tenant_id: UUID, benefit_period_id: UUID, service_date: date, meal_type: str
    ) -> list[StudentAssignment]:
        existing = (
            select(MealAttendance.student_id)
            .where(
                MealAttendance.tenant_id == tenant_id,
                MealAttendance.benefit_period_id == benefit_period_id,
                MealAttendance.service_date == service_date,
                MealAttendance.meal_type == meal_type,
            )
            .scalar_subquery()
        )
        stmt = (
            select(StudentAssignment)
            .where(
                StudentAssignment.tenant_id == tenant_id,
                StudentAssignment.benefit_period_id == benefit_period_id,
                StudentAssignment.status == "ASSIGNED",
                StudentAssignment.student_id.not_in(existing),
            )
            .order_by(StudentAssignment.created_at, StudentAssignment.id)
        )
        return list(await self.session.scalars(stmt))
