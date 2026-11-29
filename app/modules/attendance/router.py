from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile

from app.core.pagination import Pagination
from app.db.session import SessionDep
from app.modules.attendance.repository import AttendanceRepository
from app.modules.attendance.schemas import (
    CheckInResponse,
    CloseWindowsRequest,
    CloseWindowsResponse,
    JustifyAttendanceRequest,
    MealAttendanceResponse,
)
from app.modules.attendance.service import AttendanceService
from app.modules.auth.dependencies import require_roles
from app.modules.benefits.repository import BenefitRepository
from app.modules.biometrics.engine import get_engine
from app.modules.biometrics.repository import BiometricsRepository
from app.modules.biometrics.service import BiometricService
from app.modules.students.repository import StudentRepository
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.responses import ApiResponse, PaginatedResponse
from app.shared.types import Role

router = APIRouter(tags=["attendance"])

ReaderDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN, Role.CHECKER))]
ManagerDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN))]
SuperadminDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN))]


def get_attendance_service(session: SessionDep) -> AttendanceService:
    try:
        engine = get_engine()
        biometric_service: BiometricService | None = BiometricService(
            BiometricsRepository(session), StudentRepository(session), engine
        )
    except Exception:
        biometric_service = None
    return AttendanceService(
        AttendanceRepository(session),
        BenefitRepository(session),
        StudentRepository(session),
        TenantRepository(session),
        biometric_service,
    )


AttendanceServiceDep = Annotated[AttendanceService, Depends(get_attendance_service)]
FramesDep = Annotated[list[UploadFile], File(...)]


@router.post(
    "/tenants/{tenant_id}/meal-attendances/check-in",
    response_model=ApiResponse[CheckInResponse],
    name="MEAL_ATTENDANCE_CHECK_IN",
    summary="Registrar asistencia biométrica de un becario",
)
async def check_in(
    tenant_id: UUID,
    frames: FramesDep,
    requester: ReaderDep,
    service: AttendanceServiceDep,
    student_id: Annotated[UUID | None, Form(alias="studentId")] = None,
    rfid: Annotated[str | None, Form()] = None,
    meal_type: Annotated[str | None, Form(alias="mealType")] = None,
) -> ApiResponse[CheckInResponse]:
    data = await service.check_in(
        requester, tenant_id, frames=frames, student_id=student_id, rfid=rfid, meal_type=meal_type
    )
    return ApiResponse(data=data)


@router.get(
    "/tenants/{tenant_id}/meal-attendances",
    response_model=PaginatedResponse[MealAttendanceResponse],
    name="MEAL_ATTENDANCE_LIST",
    summary="Listar asistencias de una cafetería",
)
async def list_attendances(
    tenant_id: UUID,
    requester: ReaderDep,
    service: AttendanceServiceDep,
    service_date: Annotated[date | None, Query(alias="serviceDate")] = None,
    meal_type: Annotated[str | None, Query(alias="mealType")] = None,
    attendance_status: Annotated[str | None, Query(alias="status")] = None,
    student_id: Annotated[UUID | None, Query(alias="studentId")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
) -> PaginatedResponse[MealAttendanceResponse]:
    offset = (page - 1) * page_size
    items, total = await service.list_attendances(
        requester,
        tenant_id,
        service_date=service_date,
        meal_type=meal_type,
        status=attendance_status,
        student_id=student_id,
        offset=offset,
        limit=page_size,
    )
    total_pages = max(1, (total + page_size - 1) // page_size)
    return PaginatedResponse(
        data=items,
        pagination=Pagination(
            page=page,
            page_size=page_size,
            sort_by="serviceDate",
            sort_direction="DESC",
            total_elements=total,
            total_pages=total_pages,
        ),
    )


@router.patch(
    "/meal-attendances/{attendance_id}/justify",
    response_model=ApiResponse[MealAttendanceResponse],
    name="MEAL_ATTENDANCE_JUSTIFY",
    summary="Justificar una falta pasada",
)
async def justify_attendance(
    attendance_id: UUID,
    payload: JustifyAttendanceRequest,
    requester: ManagerDep,
    service: AttendanceServiceDep,
) -> ApiResponse[MealAttendanceResponse]:
    data = await service.justify(requester, attendance_id, payload.justification_note)
    return ApiResponse(data=data)


@router.post(
    "/internal/attendance/windows/close",
    response_model=ApiResponse[CloseWindowsResponse],
    name="MEAL_WINDOW_CLOSE",
    summary="Cerrar ventanas de comida vencidas (idempotente)",
)
async def close_windows(
    requester: SuperadminDep,
    service: AttendanceServiceDep,
    payload: Annotated[CloseWindowsRequest | None, Body()] = None,
) -> ApiResponse[CloseWindowsResponse]:
    req = payload or CloseWindowsRequest()
    data = await service.close_windows(
        tenant_id=req.tenant_id,
        service_date=req.service_date,
        meal_type=req.meal_type,
        requester=requester,
    )
    return ApiResponse(data=data)
