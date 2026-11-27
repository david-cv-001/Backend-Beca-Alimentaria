from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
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

    def _base(
        self,
        tenant_id: UUID | None,
        *,
        assignment_status: str | None = None,
        period_id: UUID | None = None,
    ) -> Select[Any]:
        stmt = select(Student).join(Student.tenant).options(contains_eager(Student.tenant))
        if tenant_id is not None:
            stmt = stmt.where(Student.tenant_id == tenant_id)
        if assignment_status is not None:
            if period_id is None:
                raise BadRequestException("No hay un periodo de beca activo")
            stmt = stmt.join(
                StudentAssignment,
                (StudentAssignment.student_id == Student.id)
                & (StudentAssignment.benefit_period_id == period_id)
                & (StudentAssignment.status == assignment_status),
            )
        return stmt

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
    ) -> list[Student]:
        base = self._base(tenant_id, assignment_status=assignment_status, period_id=period_id)
        stmt = self._ordered(base, sort_field, sort_direction)
        result = await self.session.scalars(stmt.offset(offset).limit(limit))
        return list(result)

    async def count(
        self,
        *,
        tenant_id: UUID | None,
        assignment_status: str | None = None,
        period_id: UUID | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(Student)
        if tenant_id is not None:
            stmt = stmt.where(Student.tenant_id == tenant_id)
        if assignment_status is not None:
            if period_id is None:
                raise BadRequestException("No hay un periodo de beca activo")
            stmt = stmt.join(
                StudentAssignment,
                (StudentAssignment.student_id == Student.id)
                & (StudentAssignment.benefit_period_id == period_id)
                & (StudentAssignment.status == assignment_status),
            )
        return await self.session.scalar(stmt) or 0

    async def find_by_id(
        self, student_id: UUID, *, tenant_id: UUID | None = None
    ) -> Student | None:
        stmt = select(Student).where(Student.id == student_id)
        if tenant_id is not None:
            stmt = stmt.where(Student.tenant_id == tenant_id)
        return await self.session.scalar(stmt)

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
