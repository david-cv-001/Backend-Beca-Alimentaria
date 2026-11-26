from uuid import UUID

from app.core.errors import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.core.pagination import Page, PageParams
from app.modules.students.models import Student
from app.modules.students.repository import StudentRepository
from app.modules.students.schemas import CreateStudentRequest, UpdateStudentRequest
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.types import Role


class StudentService:
    """Reglas de negocio de becarios.

    Un ``ADMIN`` o ``CHECKER`` solo ve y gestiona becarios de su cafetería; un
    ``SUPERADMIN`` opera entre cafeterías e indica siempre la cafetería destino.
    """

    def __init__(self, repository: StudentRepository, tenant_repository: TenantRepository) -> None:
        self.repository = repository
        self.tenant_repository = tenant_repository

    async def list_students(self, requester: User, params: PageParams) -> Page[Student]:
        tenant_id = self._scope(requester)
        students = await self.repository.find_all(
            tenant_id=tenant_id,
            offset=params.offset,
            limit=params.limit,
            sort_field=params.sort_field,
            sort_direction=params.sort_direction,
        )
        total = await self.repository.count(tenant_id=tenant_id)
        return Page(items=students, total=total)

    async def get_student(self, requester: User, student_id: UUID) -> Student:
        student = await self.repository.find_by_id(student_id, tenant_id=self._scope(requester))
        if student is None:
            raise NotFoundException("No existe el becario solicitado")
        return student

    async def create_student(self, requester: User, data: CreateStudentRequest) -> Student:
        tenant = await self._resolve_tenant(requester, data.tenant_id)
        await self._ensure_unique(data.student_number, tenant.id)
        student = Student(
            tenant=tenant,
            student_number=data.student_number,
            full_name=data.full_name,
            active=data.active,
        )
        await self.repository.add(student)
        await self.repository.session.commit()
        return student

    async def update_student(
        self, requester: User, student_id: UUID, data: UpdateStudentRequest
    ) -> Student:
        student = await self.get_student(requester, student_id)
        tenant = await self._resolve_tenant(requester, data.tenant_id)
        await self._ensure_unique(data.student_number, tenant.id, exclude_id=student_id)

        student.tenant = tenant
        student.student_number = data.student_number
        student.full_name = data.full_name
        student.active = data.active
        await self.repository.session.commit()
        return student

    async def change_status(self, requester: User, student_id: UUID, active: bool) -> Student:
        student = await self.get_student(requester, student_id)
        student.active = active
        await self.repository.session.commit()
        return student

    @staticmethod
    def _scope(requester: User) -> UUID | None:
        """``SUPERADMIN`` opera sin filtro; el resto queda en su cafetería."""
        if requester.role == Role.SUPERADMIN.value:
            return None
        return requester.tenant_id

    async def _resolve_tenant(self, requester: User, tenant_id: UUID | None) -> Tenant:
        """Resuelve la cafetería destino; el ``tenant_id`` del payload nunca amplía el alcance."""
        if requester.role != Role.SUPERADMIN.value:
            if requester.tenant_id is None:
                raise ForbiddenException()
            tenant_id = requester.tenant_id
        if tenant_id is None:
            raise BadRequestException("Debe indicar la cafetería del becario")
        tenant = await self.tenant_repository.find_by_id(tenant_id)
        if tenant is None:
            raise BadRequestException("La cafetería indicada no existe")
        return tenant

    async def _ensure_unique(
        self, student_number: str, tenant_id: UUID, *, exclude_id: UUID | None = None
    ) -> None:
        existing = await self.repository.find_by_student_number(
            student_number, tenant_id=tenant_id, exclude_id=exclude_id
        )
        if existing is not None:
            raise ConflictException("Ya existe un becario con esa matrícula en la cafetería")
