from dataclasses import dataclass
from uuid import UUID

from app.core.errors import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.modules.benefits.models import BenefitPeriod, StudentAssignment
from app.modules.benefits.repository import BenefitRepository
from app.modules.benefits.schemas import BenefitPeriodResponse, CapacityResponse
from app.modules.students.repository import StudentRepository
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.types import Role


@dataclass(frozen=True)
class CapacityData:
    tenant_id: UUID
    period_code: str | None
    capacity: int
    assigned_count: int
    available_slots: int
    waitlist_count: int


class BenefitService:
    """Reglas de cupo y asignación de fichas de beca alimentaria."""

    def __init__(
        self,
        repository: BenefitRepository,
        tenant_repository: TenantRepository,
        student_repository: StudentRepository,
    ) -> None:
        self.repository = repository
        self.tenant_repository = tenant_repository
        self.student_repository = student_repository

    async def list_periods(self) -> list[BenefitPeriodResponse]:
        periods = await self.repository.list_periods()
        result: list[BenefitPeriodResponse] = []
        for period in periods:
            assigned = await self.repository.count_global_assigned(period.id)
            waitlist = await self.repository.count_global_waitlist(period.id)
            result.append(
                BenefitPeriodResponse(
                    id=period.id,
                    code=period.code,
                    start_date=period.start_date,
                    end_date=period.end_date,
                    total_slots=period.total_slots,
                    absence_limit=period.absence_limit,
                    active=period.active,
                    assigned_count=assigned,
                    available_slots=period.total_slots - assigned,
                    waitlist_count=waitlist,
                )
            )
        return result

    async def get_capacity(self, tenant_id: UUID) -> CapacityData:
        tenant = await self.tenant_repository.find_by_id(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")
        period = await self.repository.get_active_period()
        if period is None:
            return CapacityData(tenant_id, None, tenant.capacity, 0, tenant.capacity, 0)

        assigned = await self.repository.count_assigned(tenant_id, period.id)
        waitlist = await self.repository.count_waitlist(tenant_id, period.id)
        return CapacityData(
            tenant_id=tenant_id,
            period_code=period.code,
            capacity=tenant.capacity,
            assigned_count=assigned,
            available_slots=max(0, tenant.capacity - assigned),
            waitlist_count=waitlist,
        )

    async def capacity_response(self, tenant_id: UUID) -> CapacityResponse:
        data = await self.get_capacity(tenant_id)
        return CapacityResponse(**data.__dict__)

    async def assign_student(
        self, requester: User, tenant_id: UUID, student_id: UUID
    ) -> StudentAssignment:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.get_active_period(for_update=True)
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")
        student = await self.student_repository.find_by_id(student_id, tenant_id=tenant_id)
        if student is None:
            raise NotFoundException("No existe el becario solicitado")
        if not student.active:
            raise BadRequestException("El becario está inactivo")

        assignment = await self.repository.find_assignment(student_id, period.id)
        if assignment is not None and assignment.status == "ASSIGNED":
            raise ConflictException("El becario ya tiene una ficha activa")

        await self._ensure_capacity(period, tenant)
        if assignment is None:
            assignment = StudentAssignment(
                student_id=student_id,
                tenant_id=tenant_id,
                benefit_period_id=period.id,
                status="ASSIGNED",
            )
        else:
            self._activate(assignment)
        await self.repository.save(assignment)
        await self.repository.session.commit()
        return assignment

    async def release_student(
        self, requester: User, tenant_id: UUID, student_id: UUID
    ) -> StudentAssignment:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.get_active_period(for_update=True)
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")
        assignment = await self.repository.find_assignment(
            student_id, period.id, tenant_id=tenant_id
        )
        if assignment is None or assignment.status != "ASSIGNED":
            raise NotFoundException("El becario no tiene una ficha activa en esta cafetería")
        assignment.status = "WAITLIST"
        await self.repository.session.commit()
        return assignment

    async def promote_waitlist(
        self, requester: User, tenant_id: UUID, student_id: UUID | None = None
    ) -> StudentAssignment:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.get_active_period(for_update=True)
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")

        if student_id is not None:
            candidate = await self.repository.find_assignment(
                student_id, period.id, tenant_id=tenant_id
            )
            if candidate is None or candidate.status != "WAITLIST":
                raise NotFoundException("El becario no está en la lista de espera")
        else:
            candidates = await self.repository.list_waitlist(tenant_id, period.id)
            if not candidates:
                raise ConflictException("No hay becarios en la lista de espera")
            candidate = candidates[0]

        await self._ensure_capacity(period, tenant)
        self._activate(candidate)
        await self.repository.session.commit()
        return candidate

    async def find_assignment(self, student_id: UUID, period_id: UUID) -> StudentAssignment | None:
        return await self.repository.find_assignment(student_id, period_id)

    async def _ensure_capacity(self, period: BenefitPeriod, tenant: Tenant) -> None:
        global_assigned = await self.repository.count_global_assigned(period.id)
        if global_assigned >= period.total_slots:
            raise ConflictException("No quedan fichas disponibles en el periodo")
        tenant_assigned = await self.repository.count_assigned(tenant.id, period.id)
        if tenant_assigned >= tenant.capacity:
            raise ConflictException("La cafetería no tiene cupo disponible")

    @staticmethod
    def _activate(assignment: StudentAssignment) -> None:
        assignment.status = "ASSIGNED"
        assignment.absence_count = 0
        assignment.revoked_reason = None

    @staticmethod
    def _ensure_scope(requester: User, tenant_id: UUID) -> None:
        if requester.role == Role.SUPERADMIN.value:
            return
        if requester.tenant_id is None or requester.tenant_id != tenant_id:
            raise ForbiddenException()
