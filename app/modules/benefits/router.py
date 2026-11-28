from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Pagination
from app.db.session import SessionDep
from app.modules.auth.dependencies import require_roles
from app.modules.benefits.repository import BenefitRepository
from app.modules.benefits.schemas import (
    AssignmentResponse,
    AssignStudentRequest,
    BenefitPeriodResponse,
    CapacityResponse,
    PromoteRequest,
    SetCapacityRequest,
)
from app.modules.benefits.service import BenefitService
from app.modules.students.repository import StudentRepository
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.shared.responses import ApiResponse, PaginatedResponse
from app.shared.types import Role

router = APIRouter(tags=["benefits"])

ReaderDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN, Role.CHECKER))]
ManagerDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN))]


def get_benefit_service(session: SessionDep) -> BenefitService:
    return BenefitService(
        BenefitRepository(session),
        TenantRepository(session),
        StudentRepository(session),
    )


BenefitServiceDep = Annotated[BenefitService, Depends(get_benefit_service)]


@router.get(
    "/benefit-periods",
    response_model=PaginatedResponse[BenefitPeriodResponse],
    name="BENEFIT_PERIOD_LIST",
    summary="Listar periodos de beca",
)
async def list_benefit_periods(
    _: ReaderDep,
    service: BenefitServiceDep,
) -> PaginatedResponse[BenefitPeriodResponse]:
    periods = await service.list_periods()
    return PaginatedResponse(data=periods, pagination=_catalog_pagination(len(periods)))


@router.get(
    "/tenants/{tenant_id}/capacity",
    response_model=ApiResponse[CapacityResponse],
    name="CAPACITY_GET",
    summary="Ver cupo de una cafetería",
)
async def get_capacity(
    tenant_id: UUID,
    _: ReaderDep,
    service: BenefitServiceDep,
    period_id: Annotated[UUID | None, Query(alias="periodId")] = None,
) -> ApiResponse[CapacityResponse]:
    return ApiResponse(data=await service.capacity_response(tenant_id, period_id))


@router.put(
    "/tenants/{tenant_id}/periods/{period_id}/capacity",
    response_model=ApiResponse[CapacityResponse],
    name="CAPACITY_UPDATE",
    summary="Fijar el cupo de una cafetería en un periodo",
)
async def set_period_capacity(
    tenant_id: UUID,
    period_id: UUID,
    payload: SetCapacityRequest,
    requester: ManagerDep,
    service: BenefitServiceDep,
) -> ApiResponse[CapacityResponse]:
    data = await service.set_period_capacity(requester, tenant_id, period_id, payload.capacity)
    return ApiResponse(data=CapacityResponse(**data.__dict__))


@router.delete(
    "/tenants/{tenant_id}/periods/{period_id}/capacity",
    response_model=ApiResponse[CapacityResponse],
    name="CAPACITY_DELETE",
    summary="Volver al cupo por defecto de la cafetería",
)
async def clear_period_capacity(
    tenant_id: UUID,
    period_id: UUID,
    requester: ManagerDep,
    service: BenefitServiceDep,
) -> ApiResponse[CapacityResponse]:
    data = await service.clear_period_capacity(requester, tenant_id, period_id)
    return ApiResponse(data=CapacityResponse(**data.__dict__))


@router.post(
    "/tenants/{tenant_id}/assignments",
    response_model=ApiResponse[AssignmentResponse],
    status_code=status.HTTP_201_CREATED,
    name="ASSIGNMENT_CREATE",
    summary="Asignar ficha a un becario",
)
async def assign_student(
    tenant_id: UUID,
    payload: AssignStudentRequest,
    requester: ManagerDep,
    service: BenefitServiceDep,
) -> ApiResponse[AssignmentResponse]:
    assignment = await service.assign_student(requester, tenant_id, payload.student_id)
    return ApiResponse(data=AssignmentResponse.from_assignment(assignment))


@router.delete(
    "/tenants/{tenant_id}/assignments/{student_id}",
    response_model=ApiResponse[AssignmentResponse],
    name="ASSIGNMENT_DELETE",
    summary="Pasar una ficha a lista de espera",
)
async def release_student(
    tenant_id: UUID,
    student_id: UUID,
    requester: ManagerDep,
    service: BenefitServiceDep,
) -> ApiResponse[AssignmentResponse]:
    assignment = await service.release_student(requester, tenant_id, student_id)
    return ApiResponse(data=AssignmentResponse.from_assignment(assignment))


@router.post(
    "/tenants/{tenant_id}/waitlist/promote",
    response_model=ApiResponse[AssignmentResponse],
    name="WAITLIST_PROMOTE",
    summary="Promover un becario de la lista de espera",
)
async def promote_waitlist(
    tenant_id: UUID,
    payload: PromoteRequest,
    requester: ManagerDep,
    service: BenefitServiceDep,
) -> ApiResponse[AssignmentResponse]:
    assignment = await service.promote_waitlist(requester, tenant_id, payload.student_id)
    return ApiResponse(data=AssignmentResponse.from_assignment(assignment))


def _catalog_pagination(total: int) -> Pagination:
    """Los periodos son un catálogo corto; se devuelven todos en una sola página."""
    return Pagination(
        page=1,
        page_size=max(total, 1),
        sort_by="code",
        sort_direction="ASC",
        total_elements=total,
        total_pages=1,
    )
