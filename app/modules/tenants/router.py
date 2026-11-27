from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.pagination import PageParams, Pagination
from app.db.session import SessionDep
from app.modules.auth.dependencies import require_roles
from app.modules.benefits.repository import BenefitRepository
from app.modules.benefits.service import BenefitService
from app.modules.students.repository import StudentRepository
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.tenants.schemas import (
    CreateTenantRequest,
    TenantResponse,
    TenantStatusRequest,
    UpdateTenantRequest,
)
from app.modules.tenants.service import TenantService
from app.modules.users.models import User
from app.shared.responses import ApiResponse, PaginatedResponse
from app.shared.types import Role

router = APIRouter(prefix="/tenants", tags=["tenants"])

SuperadminDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN))]


class TenantPageParams(PageParams):
    default_sort = "name:asc"


TenantPageParamsDep = Annotated[TenantPageParams, Depends(TenantPageParams)]


def get_tenant_service(session: SessionDep) -> TenantService:
    return TenantService(TenantRepository(session))


TenantServiceDep = Annotated[TenantService, Depends(get_tenant_service)]


def get_benefit_service(session: SessionDep) -> BenefitService:
    return BenefitService(
        BenefitRepository(session),
        TenantRepository(session),
        StudentRepository(session),
    )


BenefitServiceDep = Annotated[BenefitService, Depends(get_benefit_service)]


async def _tenant_response(tenant: Tenant, benefit_service: BenefitService) -> TenantResponse:
    """Añade los contadores de cupo calculados para el periodo activo."""
    counts = await benefit_service.get_capacity(tenant.id)
    return TenantResponse.from_tenant(
        tenant,
        period_code=counts.period_code,
        assigned_count=counts.assigned_count,
        available_slots=counts.available_slots,
        waitlist_count=counts.waitlist_count,
    )


@router.get(
    "",
    response_model=PaginatedResponse[TenantResponse],
    name="TENANT_LIST",
    summary="Listar cafeterías",
)
async def list_tenants(
    _: SuperadminDep,
    params: TenantPageParamsDep,
    service: TenantServiceDep,
    benefit_service: BenefitServiceDep,
) -> PaginatedResponse[TenantResponse]:
    page = await service.list_tenants(params)
    responses: list[TenantResponse] = []
    for tenant in page.items:
        responses.append(await _tenant_response(tenant, benefit_service))
    return PaginatedResponse(
        data=responses,
        pagination=Pagination.build(params, page.total),
    )


@router.get(
    "/{tenant_id}",
    response_model=ApiResponse[TenantResponse],
    name="TENANT_GET",
    summary="Obtener una cafetería",
)
async def get_tenant(
    tenant_id: UUID,
    _: SuperadminDep,
    service: TenantServiceDep,
    benefit_service: BenefitServiceDep,
) -> ApiResponse[TenantResponse]:
    tenant = await service.get_tenant(tenant_id)
    return ApiResponse(data=await _tenant_response(tenant, benefit_service))


@router.post(
    "",
    response_model=ApiResponse[TenantResponse],
    status_code=status.HTTP_201_CREATED,
    name="TENANT_CREATE",
    summary="Crear una cafetería",
)
async def create_tenant(
    payload: CreateTenantRequest,
    _: SuperadminDep,
    service: TenantServiceDep,
    benefit_service: BenefitServiceDep,
) -> ApiResponse[TenantResponse]:
    tenant = await service.create_tenant(payload)
    return ApiResponse(data=await _tenant_response(tenant, benefit_service))


@router.put(
    "/{tenant_id}",
    response_model=ApiResponse[TenantResponse],
    name="TENANT_UPDATE",
    summary="Actualizar una cafetería",
)
async def update_tenant(
    tenant_id: UUID,
    payload: UpdateTenantRequest,
    _: SuperadminDep,
    service: TenantServiceDep,
    benefit_service: BenefitServiceDep,
) -> ApiResponse[TenantResponse]:
    tenant = await service.update_tenant(tenant_id, payload)
    return ApiResponse(data=await _tenant_response(tenant, benefit_service))


@router.patch(
    "/{tenant_id}/status",
    response_model=ApiResponse[TenantResponse],
    name="TENANT_STATUS",
    summary="Cambiar el estado de una cafetería",
)
async def change_tenant_status(
    tenant_id: UUID,
    payload: TenantStatusRequest,
    _: SuperadminDep,
    service: TenantServiceDep,
    benefit_service: BenefitServiceDep,
) -> ApiResponse[TenantResponse]:
    tenant = await service.change_status(tenant_id, payload.active)
    return ApiResponse(data=await _tenant_response(tenant, benefit_service))
