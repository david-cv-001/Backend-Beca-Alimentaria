from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import PageParams, Pagination
from app.db.session import SessionDep
from app.modules.auth.dependencies import require_roles
from app.modules.benefits.repository import BenefitRepository
from app.modules.students.repository import StudentRepository
from app.modules.students.schemas import (
    CreateStudentRequest,
    CredentialRequest,
    CredentialResponse,
    StudentResponse,
    StudentStatusRequest,
    UpdateStudentRequest,
)
from app.modules.students.service import StudentService
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.responses import ApiResponse, PaginatedResponse
from app.shared.types import Role

router = APIRouter(prefix="/students", tags=["students"])

ReaderDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN, Role.CHECKER))]
ManagerDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN))]


class StudentPageParams(PageParams):
    default_sort = "studentNumber:asc"


StudentPageParamsDep = Annotated[StudentPageParams, Depends(StudentPageParams)]


def get_student_service(session: SessionDep) -> StudentService:
    return StudentService(
        StudentRepository(session),
        TenantRepository(session),
        BenefitRepository(session),
    )


StudentServiceDep = Annotated[StudentService, Depends(get_student_service)]


@router.get(
    "",
    response_model=PaginatedResponse[StudentResponse],
    name="STUDENT_LIST",
    summary="Listar becarios",
)
async def list_students(
    requester: ReaderDep,
    params: StudentPageParamsDep,
    service: StudentServiceDep,
    assignment_status: Annotated[str | None, Query(alias="assignmentStatus")] = None,
    search: Annotated[str | None, Query(alias="search", max_length=120)] = None,
) -> PaginatedResponse[StudentResponse]:
    page = await service.list_students(
        requester, params, assignment_status=assignment_status, search=search
    )
    return PaginatedResponse(
        data=await service.build_responses(page.items),
        pagination=Pagination.build(params, page.total),
    )


@router.get(
    "/{student_id}",
    response_model=ApiResponse[StudentResponse],
    name="STUDENT_GET",
    summary="Obtener un becario",
)
async def get_student(
    student_id: UUID,
    requester: ReaderDep,
    service: StudentServiceDep,
) -> ApiResponse[StudentResponse]:
    student = await service.get_student(requester, student_id)
    return ApiResponse(data=await service.build_response(student))


@router.post(
    "",
    response_model=ApiResponse[StudentResponse],
    status_code=status.HTTP_201_CREATED,
    name="STUDENT_CREATE",
    summary="Crear un becario",
)
async def create_student(
    payload: CreateStudentRequest,
    requester: ManagerDep,
    service: StudentServiceDep,
) -> ApiResponse[StudentResponse]:
    student = await service.create_student(requester, payload)
    return ApiResponse(data=await service.build_response(student))


@router.put(
    "/{student_id}",
    response_model=ApiResponse[StudentResponse],
    name="STUDENT_UPDATE",
    summary="Actualizar un becario",
)
async def update_student(
    student_id: UUID,
    payload: UpdateStudentRequest,
    requester: ManagerDep,
    service: StudentServiceDep,
) -> ApiResponse[StudentResponse]:
    student = await service.update_student(requester, student_id, payload)
    return ApiResponse(data=await service.build_response(student))


@router.patch(
    "/{student_id}/status",
    response_model=ApiResponse[StudentResponse],
    name="STUDENT_STATUS",
    summary="Cambiar el estado de un becario",
)
async def change_student_status(
    student_id: UUID,
    payload: StudentStatusRequest,
    requester: ManagerDep,
    service: StudentServiceDep,
) -> ApiResponse[StudentResponse]:
    student = await service.change_status(requester, student_id, payload.active)
    return ApiResponse(data=await service.build_response(student))


@router.put(
    "/{student_id}/credential",
    response_model=ApiResponse[CredentialResponse],
    name="STUDENT_CREDENTIAL_SET",
    summary="Asignar credencial RFID (sin unicidad)",
)
async def set_credential(
    student_id: UUID,
    payload: CredentialRequest,
    requester: ManagerDep,
    service: StudentServiceDep,
) -> ApiResponse[CredentialResponse]:
    masked = await service.set_credential(requester, student_id, payload.rfid)
    return ApiResponse(data=CredentialResponse(rfid_masked=masked))


@router.delete(
    "/{student_id}/credential",
    response_model=ApiResponse[CredentialResponse],
    name="STUDENT_CREDENTIAL_DELETE",
    summary="Quitar credencial RFID",
)
async def clear_credential(
    student_id: UUID,
    requester: ManagerDep,
    service: StudentServiceDep,
) -> ApiResponse[CredentialResponse]:
    await service.clear_credential(requester, student_id)
    return ApiResponse(data=CredentialResponse(rfid_masked=None))
