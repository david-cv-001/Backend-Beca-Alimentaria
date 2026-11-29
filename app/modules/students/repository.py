from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager

from app.core.errors import BadRequestException
from app.modules.benefits.models import StudentAssignment
from app.modules.students.models import Student
from app.modules.tenants.models import Tenant


class StudentRepository:
    """Acceso a datos de becarios."""

    SORTABLE: dict[str, Any] = {
        "studentNumber": Student.student_number,
        "student_number": Student.student_number,
        "fullName": Student.full_name,
        "full_name": Student.full_name,
        "active": Student.active,
        "tenantName": Tenant.name,
        "tenant_name": Tenant.name,
        "createdAt": Student.created_at,
        "created_at": Student.created_at,
    }

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _like_pattern(value: str) -> str:
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped.lower()}%"

    @classmethod
    def _apply_search(cls, stmt: Select[Any], search: str | None, rfid: str | None) -> Select[Any]:
        if not search:
            return stmt
        conditions: list[ColumnElement[bool]] = [
            func.lower(Student.student_number).like(cls._like_pattern(search), escape="\\"),
            func.lower(Student.full_name).like(cls._like_pattern(search), escape="\\"),
        ]
        if rfid:
            conditions.append(Student.rfid == rfid)
        return stmt.where(or_(*conditions))

    @staticmethod
    def _apply_scope(
        stmt: Select[Any],
        tenant_id: UUID | None,
        assignment_status: str | None,
        period_id: UUID | None,
    ) -> Select[Any]:
        if tenant_id is not None:
            stmt = stmt.where(Student.tenant_id == tenant_id)
        if assignment_status is None:
            return stmt
        if period_id is None:
            raise BadRequestException("No hay un periodo de beca activo")
        if assignment_status == "UNASSIGNED":
            return stmt.outerjoin(
                StudentAssignment,
                (StudentAssignment.student_id == Student.id)
                & (StudentAssignment.benefit_period_id == period_id),
            ).where(StudentAssignment.id.is_(None))
        return stmt.join(
            StudentAssignment,
            (StudentAssignment.student_id == Student.id)
            & (StudentAssignment.benefit_period_id == period_id)
            & (StudentAssignment.status == assignment_status),
        )

    def _base(
        self,
        tenant_id: UUID | None,
        *,
        assignment_status: str | None = None,
        period_id: UUID | None = None,
        search: str | None = None,
        rfid: str | None = None,
    ) -> Select[Any]:
        stmt = select(Student).join(Student.tenant).options(contains_eager(Student.tenant))
        stmt = self._apply_scope(stmt, tenant_id, assignment_status, period_id)
        return self._apply_search(stmt, search, rfid)

    def _ordered(self, stmt: Select[Any], sort_field: str, sort_direction: str) -> Select[Any]:
        column = self.SORTABLE.get(sort_field)
        if column is None:
            raise BadRequestException(f"Campo de ordenamiento no permitido: {sort_field}")
        return stmt.order_by(column.asc() if sort_direction == "ASC" else column.desc())

    async def find_all(
        self,
        *,
        tenant_id: UUID | None,
        offset: int,
        limit: int,
        sort_field: str,
        sort_direction: str,
        assignment_status: str | None = None,
        period_id: UUID | None = None,
        search: str | None = None,
        rfid: str | None = None,
    ) -> list[Student]:
        base = self._base(
            tenant_id,
            assignment_status=assignment_status,
            period_id=period_id,
            search=search,
            rfid=rfid,
        )
        stmt = self._ordered(base, sort_field, sort_direction)
        result = await self.session.scalars(stmt.offset(offset).limit(limit))
        return list(result)

    async def count(
        self,
        *,
        tenant_id: UUID | None,
        assignment_status: str | None = None,
        period_id: UUID | None = None,
        search: str | None = None,
        rfid: str | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(Student)
        stmt = self._apply_scope(stmt, tenant_id, assignment_status, period_id)
        stmt = self._apply_search(stmt, search, rfid)
        return await self.session.scalar(stmt) or 0

    async def find_by_id(
        self,
        student_id: UUID,
        *,
        tenant_id: UUID | None = None,
        for_update: bool = False,
    ) -> Student | None:
        stmt = select(Student).where(Student.id == student_id)
        if tenant_id is not None:
            stmt = stmt.where(Student.tenant_id == tenant_id)
        if for_update:
            stmt = stmt.with_for_update(of=Student)
        return await self.session.scalar(stmt)

    async def find_by_ids(self, student_ids: Sequence[UUID]) -> list[Student]:
        if not student_ids:
            return []
        stmt = select(Student).where(Student.id.in_(student_ids))
        return list(await self.session.scalars(stmt))

    async def find_by_student_number(
        self, student_number: str, *, tenant_id: UUID, exclude_id: UUID | None = None
    ) -> Student | None:
        stmt = select(Student).where(
            Student.tenant_id == tenant_id,
            func.lower(Student.student_number) == student_number.lower(),
        )
        if exclude_id is not None:
            stmt = stmt.where(Student.id != exclude_id)
        return await self.session.scalar(stmt)

    async def add(self, student: Student) -> Student:
        self.session.add(student)
        await self.session.flush()
        return student

    async def find_all_by_rfid(
        self, rfid: str, *, tenant_id: UUID | None = None, active_only: bool = True
    ) -> list[Student]:
        stmt = select(Student).where(Student.rfid == rfid)
        if tenant_id is not None:
            stmt = stmt.where(Student.tenant_id == tenant_id)
        if active_only:
            stmt = stmt.where(Student.active.is_(True))
        return list(await self.session.scalars(stmt.order_by(Student.student_number, Student.id)))
