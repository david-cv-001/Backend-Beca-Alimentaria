from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError

from app.core.errors import (
    AmbiguousCredentialException,
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.modules.attendance.constants import AMBIGUOUS_CREDENTIAL
from app.modules.attendance.models import MealAttendance, MealWindowClosure
from app.modules.attendance.repository import AttendanceRepository
from app.modules.attendance.schemas import (
    AmbiguousCandidate,
    CheckInResponse,
    CloseWindowsResponse,
    MealAttendanceResponse,
)
from app.modules.benefits.constants import SIX_ABSENCES_REASON
from app.modules.benefits.models import BenefitPeriod
from app.modules.benefits.repository import BenefitRepository
from app.modules.biometrics.service import BiometricService
from app.modules.students.constants import mask_rfid, normalize_rfid
from app.modules.students.models import Student
from app.modules.students.repository import StudentRepository
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.types import Role


class AttendanceService:
    """Registro de asistencias, faltas automáticas y justificaciones."""

    def __init__(
        self,
        repository: AttendanceRepository,
        benefit_repository: BenefitRepository,
        student_repository: StudentRepository,
        tenant_repository: TenantRepository,
        biometric_service: BiometricService | None = None,
    ) -> None:
        self.repository = repository
        self.benefit_repository = benefit_repository
        self.student_repository = student_repository
        self.tenant_repository = tenant_repository
        self.biometric_service = biometric_service

    async def check_in(
        self,
        requester: User,
        tenant_id: UUID,
        *,
        frames: list[UploadFile],
        student_id: UUID | None = None,
        rfid: str | None = None,
        meal_type: str | None = None,
    ) -> CheckInResponse:
        self._ensure_scope(requester, tenant_id)
        tenant = await self.tenant_repository.find_by_id(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")

        period = await self.benefit_repository.get_active_period()
        if period is None:
            raise NotFoundException("No hay un periodo de beca activo")

        student = await self._resolve_student(tenant_id, student_id=student_id, rfid=rfid)
        assignment = await self.benefit_repository.find_assignment(student.id, period.id)
        if assignment is None or assignment.status != "ASSIGNED":
            raise ConflictException("El becario no tiene una ficha activa en el periodo actual")
        if assignment.tenant_id != tenant_id:
            raise ConflictException("El becario no tiene una ficha activa en esta cafetería")

        local_now = datetime.now(ZoneInfo(tenant.timezone))
        resolved_meal = self._resolve_meal_type(tenant, local_now, meal_type)
        service_date = local_now.date()

        existing = await self.repository.find_for_meal(
            student.id, period.id, service_date, resolved_meal
        )
        if existing is not None:
            raise ConflictException("El becario ya tiene registro para esta comida")

        if self.biometric_service is None:
            from app.modules.biometrics.errors import FacialEngineException

            raise FacialEngineException()
        verification = await self.biometric_service.verify(requester, student.id, frames)
        if verification.result != "MATCH":
            return CheckInResponse(
                attendance=None,
                verification_result=verification.result,
                similarity=verification.similarity,
                liveness_score=verification.liveness_score,
            )

        attendance = MealAttendance(
            tenant_id=tenant.id,
            student_id=student.id,
            benefit_period_id=period.id,
            assignment_id=assignment.id,
            meal_type=resolved_meal,
            service_date=service_date,
            status="ATTENDED",
            source="BIOMETRIC",
            checked_in_at=datetime.now(ZoneInfo("UTC")),
            verification_attempt_id=verification.attempt_id,
            recorded_by=requester.id,
        )
        try:
            await self.repository.add(attendance)
            await self.repository.session.commit()
        except IntegrityError:
            await self.repository.session.rollback()
            raise ConflictException("El becario ya tiene registro para esta comida") from None

        loaded = await self.repository.find_by_id(attendance.id)
        return CheckInResponse(
            attendance=MealAttendanceResponse.from_attendance(loaded or attendance),
            verification_result=verification.result,
            similarity=verification.similarity,
            liveness_score=verification.liveness_score,
        )

    async def list_attendances(
        self,
        requester: User,
        tenant_id: UUID,
        *,
        service_date: date | None = None,
        meal_type: str | None = None,
        status: str | None = None,
        student_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[MealAttendanceResponse], int]:
        self._ensure_scope(requester, tenant_id)
        tenant = await self.tenant_repository.find_by_id(tenant_id)
        if tenant is None:
            raise NotFoundException("No existe la cafetería solicitada")
        items = await self.repository.list_for_tenant(
            tenant_id=tenant_id,
            service_date=service_date,
            meal_type=meal_type,
            status=status,
            student_id=student_id,
            offset=offset,
            limit=limit,
        )
        total = await self.repository.count_for_tenant(
            tenant_id=tenant_id,
            service_date=service_date,
            meal_type=meal_type,
            status=status,
            student_id=student_id,
        )
        return [MealAttendanceResponse.from_attendance(item) for item in items], total

    async def justify(
        self, requester: User, attendance_id: UUID, justification_note: str
    ) -> MealAttendanceResponse:
        attendance = await self.repository.find_by_id(attendance_id)
        if attendance is None:
            raise NotFoundException("No existe el registro de asistencia")
        self._ensure_scope(requester, attendance.tenant_id)
        if attendance.status != "ABSENT":
            raise ConflictException("Solo se pueden justificar faltas registradas como ausentes")

        attendance.status = "JUSTIFIED"
        attendance.justified_by = requester.id
        attendance.justified_at = datetime.now(ZoneInfo("UTC"))
        attendance.justification_note = justification_note

        assignment = await self.benefit_repository.find_assignment(
            attendance.student_id, attendance.benefit_period_id
        )
        if assignment is not None:
            assignment.absence_count = max(0, assignment.absence_count - 1)

        await self.repository.session.commit()
        loaded = await self.repository.find_by_id(attendance.id)
        return MealAttendanceResponse.from_attendance(loaded or attendance)

    async def close_windows(
        self,
        *,
        tenant_id: UUID | None = None,
        service_date: date | None = None,
        meal_type: str | None = None,
        requester: User | None = None,
    ) -> CloseWindowsResponse:
        if requester is not None and requester.role != Role.SUPERADMIN.value:
            raise ForbiddenException()
        if tenant_id is not None:
            tenant = await self.tenant_repository.find_by_id(tenant_id)
            if tenant is None:
                raise NotFoundException("No existe la cafetería solicitada")
            tenant_ids = [tenant.id]
        else:
            tenant_ids = [t.id for t in await self.tenant_repository.find_active()]

        period = await self.benefit_repository.get_active_period()
        if period is None:
            return CloseWindowsResponse(
                processed_windows=0,
                absences_created=0,
                revoked_assignments=0,
                promoted_assignments=0,
            )

        processed = absences_created = revoked = promoted = 0
        for tid in tenant_ids:
            tenant = await self.tenant_repository.find_by_id(tid)
            period = await self.benefit_repository.get_active_period()
            if tenant is None or period is None:
                continue
            local_now = datetime.now(ZoneInfo(tenant.timezone))
            target_date = service_date or local_now.date()
            due_meals = self._due_meals(tenant, local_now, target_date, meal_type)
            for meal in due_meals:
                result = await self._close_window(tenant.id, period.id, target_date, meal)
                if result is None:
                    continue
                processed += 1
                absences_created += result[0]
                revoked += result[1]
                promoted += result[2]
        return CloseWindowsResponse(
            processed_windows=processed,
            absences_created=absences_created,
            revoked_assignments=revoked,
            promoted_assignments=promoted,
        )

    async def _close_window(
        self, tenant_id: UUID, period_id: UUID, service_date: date, meal_type: str
    ) -> tuple[int, int, int] | None:
        tenant = await self.tenant_repository.find_by_id(tenant_id)
        period = await self.benefit_repository.find_period(period_id)
        if tenant is None or period is None:
            return None

        existing = await self.repository.get_closure(tenant_id, period_id, service_date, meal_type)
        if existing is not None:
            return None

        assignments = await self.repository.assigned_without_attendance(
            tenant_id, period_id, service_date, meal_type
        )
        absences_created = revoked = promoted = 0
        for assignment in assignments:
            attendance = MealAttendance(
                tenant_id=tenant_id,
                student_id=assignment.student_id,
                benefit_period_id=period_id,
                assignment_id=assignment.id,
                meal_type=meal_type,
                service_date=service_date,
                status="ABSENT",
                source="SYSTEM",
            )
            try:
                await self.repository.add(attendance)
                await self.repository.session.flush()
            except IntegrityError:
                await self.repository.session.rollback()
                return None
            absences_created += 1
            assignment.absence_count += 1
            if assignment.absence_count >= period.absence_limit:
                assignment.status = "REVOKED"
                assignment.revoked_reason = SIX_ABSENCES_REASON
                await self.repository.session.flush()
                revoked += 1
                promoted += await self._promote_first_waitlist(tenant, period)

        closure = MealWindowClosure(
            tenant_id=tenant_id,
            benefit_period_id=period_id,
            service_date=service_date,
            meal_type=meal_type,
        )
        try:
            await self.repository.add_closure(closure)
            await self.repository.session.commit()
        except IntegrityError:
            await self.repository.session.rollback()
            return None
        return absences_created, revoked, promoted

    async def _promote_first_waitlist(self, tenant: Tenant, period: BenefitPeriod) -> int:
        capacity, _ = await self._effective_capacity(tenant, period)
        assigned = await self.benefit_repository.count_assigned(tenant.id, period.id)
        global_assigned = await self.benefit_repository.count_global_assigned(period.id)
        if assigned >= capacity or global_assigned >= period.total_slots:
            return 0
        waitlist = await self.benefit_repository.list_waitlist(tenant.id, period.id)
        if not waitlist:
            return 0
        candidate = waitlist[0]
        candidate.status = "ASSIGNED"
        candidate.absence_count = 0
        candidate.revoked_reason = None
        await self.benefit_repository.save(candidate)
        return 1

    async def _effective_capacity(self, tenant: Tenant, period: BenefitPeriod) -> tuple[int, bool]:
        override = await self.benefit_repository.find_capacity(tenant.id, period.id)
        if override is not None:
            return override.capacity, True
        return tenant.capacity, False

    async def _resolve_student(
        self, tenant_id: UUID, *, student_id: UUID | None, rfid: str | None
    ) -> Student:
        if student_id is None and (rfid is None or not rfid.strip()):
            raise BadRequestException("Debes enviar studentId o rfid")

        if student_id is not None:
            student = await self.student_repository.find_by_id(student_id)
            if student is None:
                raise NotFoundException("No existe el becario solicitado")
            if not student.active:
                raise BadRequestException("El becario está dado de baja")
            if student.tenant_id != tenant_id:
                raise ForbiddenException()
            if rfid and student.rfid and normalize_rfid(rfid) != student.rfid:
                raise BadRequestException("La credencial no corresponde al becario seleccionado")
            return student

        normalized = normalize_rfid(rfid or "")
        matches = await self.student_repository.find_all_by_rfid(
            normalized, tenant_id=tenant_id, active_only=True
        )
        if not matches:
            raise NotFoundException("No existe un becario activo con esa credencial")
        if len(matches) > 1:
            candidates = [
                AmbiguousCandidate(
                    student_id=s.id,
                    student_number=s.student_number,
                    full_name=s.full_name,
                    rfid_masked=mask_rfid(s.rfid),
                ).model_dump(mode="json")
                for s in matches
            ]
            raise AmbiguousCredentialException(
                AMBIGUOUS_CREDENTIAL,
                errors=[f"{s.student_number} - {s.full_name}" for s in matches],
                extra={"candidates": candidates},
            )
        return matches[0]

    @staticmethod
    def _resolve_meal_type(tenant: Tenant, local_now: datetime, meal_type: str | None) -> str:
        local_time = local_now.time().replace(tzinfo=None, microsecond=0)
        inferred = AttendanceService._infer_meal_type(tenant, local_time)
        if meal_type is not None:
            if meal_type not in ("BREAKFAST", "LUNCH"):
                raise BadRequestException("El tipo de comida no es válido")
            if inferred is not None and meal_type != inferred:
                raise ConflictException("El tipo de comida no corresponde a la ventana actual")
            if inferred is None:
                raise ConflictException("Fuera de ventana de desayuno/comida")
            return meal_type
        if inferred is None:
            raise ConflictException("Fuera de ventana de desayuno/comida")
        return inferred

    @staticmethod
    def _infer_meal_type(tenant: Tenant, local_time: time) -> str | None:
        if tenant.breakfast_start <= local_time < tenant.breakfast_end:
            return "BREAKFAST"
        if tenant.lunch_start <= local_time < tenant.lunch_end:
            return "LUNCH"
        return None

    @staticmethod
    def _due_meals(
        tenant: Tenant, local_now: datetime, target_date: date, requested_meal: str | None
    ) -> list[str]:
        local_date = local_now.date()
        local_time = local_now.time().replace(tzinfo=None, microsecond=0)
        meals: list[str] = []
        candidates = [requested_meal] if requested_meal else ["BREAKFAST", "LUNCH"]
        for meal in candidates:
            if meal not in ("BREAKFAST", "LUNCH"):
                raise BadRequestException("El tipo de comida no es válido")
            end = tenant.breakfast_end if meal == "BREAKFAST" else tenant.lunch_end
            if target_date < local_date or (target_date == local_date and local_time >= end):
                meals.append(meal)
        return meals

    @staticmethod
    def _ensure_scope(requester: User, tenant_id: UUID) -> None:
        if requester.role == Role.SUPERADMIN.value:
            return
        if requester.tenant_id is None or requester.tenant_id != tenant_id:
            raise ForbiddenException()
