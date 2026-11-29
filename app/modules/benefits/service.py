from collections.abc import Sequence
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
from app.modules.benefits.schemas import (
    BatchAssignmentResult,
    BatchConflict,
    BatchWaitlistResult,
    BenefitPeriodResponse,
    CapacityResponse,
)
from app.modules.students.models import Student
from app.modules.students.repository import StudentRepository
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.types import Role


@dataclass(frozen=True)
class CapacityData:
    tenant_id: UUID
    period_id: UUID | None
    period_code: str | None
    capacity: int
    assigned_count: int
    available_slots: int
    waitlist_count: int
    is_override: bool
    global_total_slots: int
    global_assigned_count: int
    global_available_slots: int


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

    async def get_capacity(self, tenant_id: UUID, period_id: UUID | None = None) -> CapacityData:
        tenant = await self.tenant_repository.find_by_id(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")
        period = await self._resolve_period(period_id)
        if period is None:
            return CapacityData(
                tenant_id=tenant_id,
                period_id=None,
                period_code=None,
                capacity=tenant.capacity,
                assigned_count=0,
                available_slots=tenant.capacity,
                waitlist_count=0,
                is_override=False,
                global_total_slots=0,
                global_assigned_count=0,
                global_available_slots=0,
            )

        capacity, is_override = await self._effective_capacity(tenant, period)
        assigned = await self.repository.count_assigned(tenant_id, period.id)
        waitlist = await self.repository.count_waitlist(tenant_id, period.id)
        global_assigned = await self.repository.count_global_assigned(period.id)
        return CapacityData(
            tenant_id=tenant_id,
            period_id=period.id,
            period_code=period.code,
            capacity=capacity,
            assigned_count=assigned,
            available_slots=max(0, capacity - assigned),
            waitlist_count=waitlist,
            is_override=is_override,
            global_total_slots=period.total_slots,
            global_assigned_count=global_assigned,
            global_available_slots=max(0, period.total_slots - global_assigned),
        )

    async def capacity_response(
        self, tenant_id: UUID, period_id: UUID | None = None
    ) -> CapacityResponse:
        data = await self.get_capacity(tenant_id, period_id)
        return CapacityResponse(**data.__dict__)

    async def set_period_capacity(
        self, requester: User, tenant_id: UUID, period_id: UUID, capacity: int
    ) -> CapacityData:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.find_period(period_id, for_update=True)
        if period is None:
            raise NotFoundException("No existe el periodo indicado")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")

        await self.repository.set_capacity(tenant_id, period_id, capacity)
        await self.repository.session.commit()
        return await self.get_capacity(tenant_id, period_id)

    async def clear_period_capacity(
        self, requester: User, tenant_id: UUID, period_id: UUID
    ) -> CapacityData:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.find_period(period_id, for_update=True)
        if period is None:
            raise NotFoundException("No existe el periodo indicado")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")

        await self.repository.delete_capacity(tenant_id, period_id)
        await self.repository.session.commit()
        return await self.get_capacity(tenant_id, period_id)

    async def update_period_slots(
        self, requester: User, period_id: UUID, total_slots: int
    ) -> BenefitPeriodResponse:
        if requester.role != Role.SUPERADMIN.value:
            raise ForbiddenException()
        period = await self.repository.find_period(period_id, for_update=True)
        if period is None:
            raise NotFoundException("No existe el periodo indicado")
        assigned = await self.repository.count_global_assigned(period.id)
        if total_slots < assigned:
            raise ConflictException("El cupo global no puede ser menor a las fichas ya asignadas")

        period.total_slots = total_slots
        await self.repository.session.commit()
        waitlist = await self.repository.count_global_waitlist(period.id)
        return BenefitPeriodResponse(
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
        await self._resolve_student_for_tenant(requester, student_id, tenant_id)

        assignment = await self.repository.find_assignment(student_id, period.id)
        if assignment is not None and assignment.status == "ASSIGNED":
            if assignment.tenant_id != tenant_id:
                raise ConflictException("El becario ya tiene una ficha activa en otra cafetería")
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
            assignment.tenant_id = tenant_id
            self._activate(assignment)
        await self.repository.save(assignment)
        await self.repository.session.commit()
        return assignment

    async def waitlist_student(
        self, requester: User, tenant_id: UUID, student_id: UUID
    ) -> StudentAssignment:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.get_active_period(for_update=True)
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")
        await self._resolve_student_for_tenant(requester, student_id, tenant_id)

        assignment = await self.repository.find_assignment(student_id, period.id)
        if assignment is not None and assignment.status == "ASSIGNED":
            if assignment.tenant_id != tenant_id:
                raise ConflictException("El becario ya tiene una ficha activa en otra cafetería")
            raise ConflictException("El becario ya tiene una ficha activa")

        if assignment is None:
            assignment = StudentAssignment(
                student_id=student_id,
                tenant_id=tenant_id,
                benefit_period_id=period.id,
                status="WAITLIST",
            )
        else:
            assignment.tenant_id = tenant_id
            assignment.status = "WAITLIST"
            assignment.revoked_reason = None
        await self.repository.save(assignment)
        await self.repository.session.commit()
        return assignment

    async def assign_students(
        self,
        requester: User,
        tenant_id: UUID,
        student_ids: Sequence[UUID],
        *,
        overflow_to_waitlist: bool = False,
    ) -> BatchAssignmentResult:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.get_active_period(for_update=True)
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")

        unique_ids = list(dict.fromkeys(student_ids))
        students = {
            student.id: student for student in await self.student_repository.find_by_ids(unique_ids)
        }
        conflicts: list[BatchConflict] = []
        assigned = 0
        waitlisted = 0

        for student_id in unique_ids:
            student = students.get(student_id)
            if student is None or (
                requester.role != Role.SUPERADMIN.value and student.tenant_id != tenant_id
            ):
                conflicts.append(BatchConflict(student_id=student_id, reason="NOT_FOUND"))
                continue
            if not student.active:
                conflicts.append(BatchConflict(student_id=student_id, reason="INACTIVE"))
                continue
            duplicate = await self.student_repository.find_by_student_number(
                student.student_number, tenant_id=tenant_id, exclude_id=student_id
            )
            if duplicate is not None:
                conflicts.append(BatchConflict(student_id=student_id, reason="DUPLICATE_NUMBER"))
                continue

            assignment = await self.repository.find_assignment(student_id, period.id)
            if assignment is not None and assignment.status == "ASSIGNED":
                conflicts.append(BatchConflict(student_id=student_id, reason="ALREADY_ASSIGNED"))
                continue

            try:
                await self._ensure_capacity(period, tenant)
            except ConflictException:
                if not overflow_to_waitlist:
                    conflicts.append(BatchConflict(student_id=student_id, reason="NO_CAPACITY"))
                    continue
                if assignment is None:
                    assignment = StudentAssignment(
                        student_id=student_id,
                        tenant_id=tenant_id,
                        benefit_period_id=period.id,
                        status="WAITLIST",
                    )
                else:
                    assignment.tenant_id = tenant_id
                    assignment.status = "WAITLIST"
                    assignment.revoked_reason = None
                await self.repository.save(assignment)
                waitlisted += 1
                continue

            if student.tenant_id != tenant_id:
                student.tenant_id = tenant_id
            if assignment is None:
                assignment = StudentAssignment(
                    student_id=student_id,
                    tenant_id=tenant_id,
                    benefit_period_id=period.id,
                    status="ASSIGNED",
                )
            else:
                assignment.tenant_id = tenant_id
                self._activate(assignment)
            await self.repository.save(assignment)
            assigned += 1

        await self.repository.session.commit()
        return BatchAssignmentResult(assigned=assigned, waitlisted=waitlisted, conflicts=conflicts)

    async def waitlist_students(
        self, requester: User, tenant_id: UUID, student_ids: Sequence[UUID]
    ) -> BatchWaitlistResult:
        self._ensure_scope(requester, tenant_id)
        period = await self.repository.get_active_period(for_update=True)
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")
        tenant = await self.tenant_repository.find_by_id_for_update(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")

        unique_ids = list(dict.fromkeys(student_ids))
        students = {
            student.id: student for student in await self.student_repository.find_by_ids(unique_ids)
        }
        conflicts: list[BatchConflict] = []
        waitlisted = 0

        for student_id in unique_ids:
            student = students.get(student_id)
            if student is None or (
                requester.role != Role.SUPERADMIN.value and student.tenant_id != tenant_id
            ):
                conflicts.append(BatchConflict(student_id=student_id, reason="NOT_FOUND"))
                continue
            if not student.active:
                conflicts.append(BatchConflict(student_id=student_id, reason="INACTIVE"))
                continue
            duplicate = await self.student_repository.find_by_student_number(
                student.student_number, tenant_id=tenant_id, exclude_id=student_id
            )
            if duplicate is not None:
                conflicts.append(BatchConflict(student_id=student_id, reason="DUPLICATE_NUMBER"))
                continue

            assignment = await self.repository.find_assignment(student_id, period.id)
            if assignment is not None and assignment.status == "ASSIGNED":
                conflicts.append(BatchConflict(student_id=student_id, reason="ALREADY_ASSIGNED"))
                continue
            if assignment is None:
                assignment = StudentAssignment(
                    student_id=student_id,
                    tenant_id=tenant_id,
                    benefit_period_id=period.id,
                    status="WAITLIST",
                )
            else:
                assignment.tenant_id = tenant_id
                assignment.status = "WAITLIST"
                assignment.revoked_reason = None
            await self.repository.save(assignment)
            waitlisted += 1

        await self.repository.session.commit()
        return BatchWaitlistResult(waitlisted=waitlisted, conflicts=conflicts)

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

    async def _resolve_student_for_tenant(
        self, requester: User, student_id: UUID, tenant_id: UUID
    ) -> Student:
        if requester.role == Role.SUPERADMIN.value:
            student = await self.student_repository.find_by_id(student_id, for_update=True)
        else:
            student = await self.student_repository.find_by_id(
                student_id, tenant_id=tenant_id, for_update=True
            )
        if student is None:
            raise NotFoundException("No existe el becario solicitado")
        if not student.active:
            raise BadRequestException("El becario está inactivo")
        if student.tenant_id != tenant_id:
            duplicate = await self.student_repository.find_by_student_number(
                student.student_number, tenant_id=tenant_id, exclude_id=student_id
            )
            if duplicate is not None:
                raise ConflictException(
                    "Ya existe un alumno con esa matrícula en la cafetería destino"
                )
            student.tenant_id = tenant_id
        return student

    async def _resolve_period(self, period_id: UUID | None) -> BenefitPeriod | None:
        if period_id is None:
            return await self.repository.get_active_period()
        period = await self.repository.find_period(period_id)
        if period is None:
            raise NotFoundException("No existe el periodo indicado")
        return period

    async def _effective_capacity(
        self, tenant: Tenant, period: BenefitPeriod, *, for_update: bool = False
    ) -> tuple[int, bool]:
        override = await self.repository.find_capacity(tenant.id, period.id, for_update=for_update)
        if override is not None:
            return override.capacity, True
        return tenant.capacity, False

    async def _ensure_capacity(self, period: BenefitPeriod, tenant: Tenant) -> None:
        global_assigned = await self.repository.count_global_assigned(period.id)
        if global_assigned >= period.total_slots:
            raise ConflictException("No quedan fichas disponibles en el periodo")
        capacity, _ = await self._effective_capacity(tenant, period, for_update=True)
        tenant_assigned = await self.repository.count_assigned(tenant.id, period.id)
        if tenant_assigned >= capacity:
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
