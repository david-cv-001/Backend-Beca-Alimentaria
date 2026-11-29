from collections.abc import Sequence
from uuid import UUID

from app.core.errors import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.core.pagination import Page, PageParams
from app.modules.benefits.constants import (
    DEFAULT_ABSENCE_LIMIT,
    STUDENT_FILTER_STATUSES,
)
from app.modules.benefits.models import BenefitPeriod, StudentAssignment
from app.modules.benefits.repository import BenefitRepository
from app.modules.students.constants import mask_rfid, normalize_rfid
from app.modules.students.models import Student
from app.modules.students.repository import StudentRepository
from app.modules.students.schemas import (
    AssignmentSummary,
    CreateStudentRequest,
    StudentResponse,
    UpdateStudentRequest,
)
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.types import Role


class StudentService:
    """Reglas de negocio de becarios.

    Un ``ADMIN`` o ``CHECKER`` solo ve y gestiona becarios de su cafetería; un
    ``SUPERADMIN`` opera entre cafeterías e indica siempre la cafetería destino.
    """

    def __init__(
        self,
        repository: StudentRepository,
        tenant_repository: TenantRepository,
        benefit_repository: BenefitRepository | None = None,
    ) -> None:
        self.repository = repository
        self.tenant_repository = tenant_repository
        self.benefit_repository = benefit_repository

    async def list_students(
        self,
        requester: User,
        params: PageParams,
        *,
        assignment_status: str | None = None,
        search: str | None = None,
    ) -> Page[Student]:
        tenant_id = self._scope(requester)
        if assignment_status is not None and assignment_status not in STUDENT_FILTER_STATUSES:
            raise BadRequestException(f"Estado de ficha no permitido: {assignment_status}")
        period = await self._active_period()
        if assignment_status is not None and period is None:
            raise BadRequestException("No hay un periodo de beca activo")

        search_value = search.strip() if search else None
        rfid_value: str | None = None
        if search_value:
            try:
                rfid_value = normalize_rfid(search_value)
            except ValueError:
                # Texto libre: puede ser matrícula o nombre, no una credencial válida.
                rfid_value = None

        students = await self.repository.find_all(
            tenant_id=tenant_id,
            offset=params.offset,
            limit=params.limit,
            sort_field=params.sort_field,
            sort_direction=params.sort_direction,
            assignment_status=assignment_status,
            period_id=period.id if period is not None else None,
            search=search_value,
            rfid=rfid_value,
        )
        total = await self.repository.count(
            tenant_id=tenant_id,
            assignment_status=assignment_status,
            period_id=period.id if period is not None else None,
            search=search_value,
            rfid=rfid_value,
        )
        return Page(items=students, total=total)

    async def get_student(self, requester: User, student_id: UUID) -> Student:
        student = await self.repository.find_by_id(student_id, tenant_id=self._scope(requester))
        if student is None:
            raise NotFoundException("No existe el becario solicitado")
        return student

    async def build_responses(self, students: Sequence[Student]) -> list[StudentResponse]:
        """Construye respuestas con la ficha vigente, sin N+1 por estudiante."""
        period = await self._active_period()
        absence_limit = period.absence_limit if period is not None else DEFAULT_ABSENCE_LIMIT
        assignments: dict[UUID, StudentAssignment] = {}
        if period is not None and self.benefit_repository is not None:
            rows = await self.benefit_repository.find_assignments(
                [student.id for student in students], period.id
            )
            assignments = {row.student_id: row for row in rows}

        return [
            StudentResponse.from_student(
                student,
                assignment=self._summary(assignments.get(student.id), period),
                absence_limit=absence_limit,
            )
            for student in students
        ]

    async def build_response(self, student: Student) -> StudentResponse:
        return (await self.build_responses([student]))[0]

    async def create_student(self, requester: User, data: CreateStudentRequest) -> Student:
        tenant = await self._resolve_tenant(requester, data.tenant_id)
        await self._ensure_unique(data.student_number, tenant.id)
        student = Student(
            tenant=tenant,
            student_number=data.student_number,
            full_name=data.full_name,
            program_code=data.program_code,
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
        student.program_code = data.program_code
        student.active = data.active
        await self.repository.session.commit()
        return student

    async def change_status(self, requester: User, student_id: UUID, active: bool) -> Student:
        student = await self.get_student(requester, student_id)
        student.active = active
        await self.repository.session.commit()
        return student

    async def set_credential(self, requester: User, student_id: UUID, rfid: str) -> str | None:
        student = await self.get_student(requester, student_id)
        try:
            student.rfid = normalize_rfid(rfid)
        except ValueError as exc:
            raise BadRequestException(str(exc)) from exc
        await self.repository.session.commit()
        return mask_rfid(student.rfid)

    async def clear_credential(self, requester: User, student_id: UUID) -> None:
        student = await self.get_student(requester, student_id)
        student.rfid = None
        await self.repository.session.commit()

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

    async def _active_period(self) -> BenefitPeriod | None:
        if self.benefit_repository is None:
            return None
        return await self.benefit_repository.get_active_period()

    @staticmethod
    def _summary(
        assignment: StudentAssignment | None, period: BenefitPeriod | None
    ) -> AssignmentSummary | None:
        if assignment is None or period is None:  # pragma: no cover - periodo siempre presente
            return None
        return AssignmentSummary(
            tenant_id=assignment.tenant_id,
            tenant_name=assignment.tenant.name,
            status=assignment.status,
            absence_count=assignment.absence_count,
            absence_limit=period.absence_limit,
            revoked_reason=assignment.revoked_reason,
        )
