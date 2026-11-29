from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile, status

from app.db.session import SessionDep
from app.modules.auth.dependencies import require_roles
from app.modules.biometrics.engine import get_engine
from app.modules.biometrics.repository import BiometricsRepository
from app.modules.biometrics.schemas import (
    BiometricStatusResponse,
    EmbeddingDeleteResponse,
    EnrollmentResponse,
    VerificationResponse,
)
from app.modules.biometrics.service import BiometricService
from app.modules.students.repository import StudentRepository
from app.modules.users.models import User
from app.shared.responses import ApiResponse
from app.shared.types import Role

router = APIRouter(prefix="/biometrics", tags=["biometrics"])

ReaderDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN, Role.CHECKER))]
ManagerDep = Annotated[User, Depends(require_roles(Role.SUPERADMIN, Role.ADMIN))]


def get_biometric_service(session: SessionDep) -> BiometricService:
    return BiometricService(
        BiometricsRepository(session),
        StudentRepository(session),
        get_engine(),
    )


BiometricServiceDep = Annotated[BiometricService, Depends(get_biometric_service)]
FramesDep = Annotated[list[UploadFile], File(...)]


@router.get(
    "/students/{student_id}/status",
    response_model=ApiResponse[BiometricStatusResponse],
    name="BIOMETRIC_STATUS",
    summary="Consultar si un becario tiene rostro enrolado",
)
async def biometric_status(
    student_id: UUID,
    requester: ReaderDep,
    service: BiometricServiceDep,
) -> ApiResponse[BiometricStatusResponse]:
    return ApiResponse(data=await service.status(requester, student_id))


@router.post(
    "/students/{student_id}/enrollments",
    response_model=ApiResponse[EnrollmentResponse],
    status_code=status.HTTP_201_CREATED,
    name="BIOMETRIC_ENROLL",
    summary="Enrolar el rostro de un becario (5 frames con vida)",
)
async def enroll(
    student_id: UUID,
    frames: FramesDep,
    requester: ManagerDep,
    service: BiometricServiceDep,
    mode: Annotated[Literal["replace", "append"], Form()] = "replace",
) -> ApiResponse[EnrollmentResponse]:
    return ApiResponse(data=await service.enroll(requester, student_id, frames, mode=mode))


@router.post(
    "/students/{student_id}/verifications",
    response_model=ApiResponse[VerificationResponse],
    name="BIOMETRIC_VERIFY",
    summary="Verificar 1:1 el rostro de un becario declarado",
)
async def verify(
    student_id: UUID,
    frames: FramesDep,
    requester: ReaderDep,
    service: BiometricServiceDep,
) -> ApiResponse[VerificationResponse]:
    return ApiResponse(data=await service.verify(requester, student_id, frames))


@router.delete(
    "/students/{student_id}/embeddings",
    response_model=ApiResponse[EmbeddingDeleteResponse],
    name="BIOMETRIC_EMBEDDINGS_DELETE",
    summary="Borrar los embeddings de un becario",
)
async def delete_embeddings(
    student_id: UUID,
    requester: ManagerDep,
    service: BiometricServiceDep,
) -> ApiResponse[EmbeddingDeleteResponse]:
    return ApiResponse(data=await service.delete_embeddings(requester, student_id))
