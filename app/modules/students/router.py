from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.pagination import PageParams, Pagination
from app.db.session import SessionDep
from app.modules.auth.dependencies import require_roles
from app.modules.students.repository import StudentRepository
from app.modules.students.schemas import (
    CreateStudentRequest,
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
    return StudentService(StudentRepository(session), TenantRepository(session))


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
) -> PaginatedResponse[StudentResponse]:
    page = await service.list_students(requester, params)
    return PaginatedResponse(
        data=[StudentResponse.from_student(student) for student in page.items],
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
    return ApiResponse(data=StudentResponse.from_student(student))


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
    return ApiResponse(data=StudentResponse.from_student(student))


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
    return ApiResponse(data=StudentResponse.from_student(student))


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
    return ApiResponse(data=StudentResponse.from_student(student))
