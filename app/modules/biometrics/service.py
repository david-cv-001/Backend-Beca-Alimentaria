import asyncio
from typing import cast
from uuid import UUID

import numpy as np
from fastapi import UploadFile

from app.core.config import settings
from app.core.errors import BadRequestException, ForbiddenException, NotFoundException
from app.modules.biometrics.constants import MODEL_VERSION
from app.modules.biometrics.engine import FaceAnalysis, FacialEngine
from app.modules.biometrics.errors import (
    FaceNotDetectedException,
    FacialEngineException,
    InvalidImageException,
)
from app.modules.biometrics.images import decode_upload
from app.modules.biometrics.models import FaceEmbedding, VerificationAttempt
from app.modules.biometrics.repository import BiometricsRepository
from app.modules.biometrics.schemas import (
    BiometricStatusResponse,
    EmbeddingDeleteResponse,
    EnrollmentResponse,
    VerificationResponse,
)
from app.modules.students.models import Student
from app.modules.students.repository import StudentRepository
from app.modules.users.models import User
from app.shared.types import Role


class BiometricService:
    """Enrolamiento y verificación 1:1 contra el becario declarado."""

    def __init__(
        self,
        repository: BiometricsRepository,
        student_repository: StudentRepository,
        engine: FacialEngine,
    ) -> None:
        self.repository = repository
        self.student_repository = student_repository
        self.engine = engine

    async def enroll(
        self,
        requester: User,
        student_id: UUID,
        frames: list[UploadFile],
        mode: str = "replace",
    ) -> EnrollmentResponse:
        student = await self._resolve_student(requester, student_id)
        analyses = await self._analyses(frames)
        liveness_score = self._mean_liveness(analyses)
        if liveness_score < settings.liveness_logit_threshold:
            raise BadRequestException("No se detectó un rostro real en los frames")

        current_count = 0
        if mode == "append":
            current_count = await self.repository.count_embeddings(
                student.id, tenant_id=student.tenant_id, model_version=MODEL_VERSION
            )
            max_embeddings = settings.face_max_embeddings
            if current_count + len(analyses) > max_embeddings:
                raise BadRequestException(
                    f"El becario ya tiene {current_count} muestras; "
                    f"agregar {len(analyses)} excede el máximo de {max_embeddings}"
                )
        else:
            # Reenrolar reemplaza las muestras anteriores del becario.
            await self.repository.delete_embeddings(student.id, tenant_id=student.tenant_id)

        embeddings = [
            FaceEmbedding(
                student_id=student.id,
                tenant_id=student.tenant_id,
                embedding=analysis.embedding,
                model_version=MODEL_VERSION,
                quality_score=analysis.liveness_score,
                created_by=requester.id,
            )
            for analysis in analyses
        ]
        await self.repository.add_embeddings(embeddings)
        await self.repository.session.commit()
        total = current_count + len(embeddings) if mode == "append" else len(embeddings)
        return EnrollmentResponse(
            student_id=student.id,
            count=total,
            model_version=MODEL_VERSION,
        )

    async def verify(
        self, requester: User, student_id: UUID, frames: list[UploadFile]
    ) -> VerificationResponse:
        student = await self._resolve_student(requester, student_id)
        try:
            analyses = await self._analyses(frames)
        except FaceNotDetectedException:
            return await self._finish(student, requester, "NO_FACE", None, None)
        except (InvalidImageException, FacialEngineException):
            await self._record_attempt(student, requester, "ERROR", None, None)
            await self.repository.session.commit()
            raise

        liveness_score = self._mean_liveness(analyses)
        if liveness_score < settings.liveness_logit_threshold:
            return await self._finish(student, requester, "LIVENESS_FAILED", None, liveness_score)

        live_embedding = self._aggregate([analysis.embedding for analysis in analyses])
        stored = [
            embedding.embedding
            for embedding in await self.repository.find_embeddings(
                student.id, tenant_id=student.tenant_id
            )
            if embedding.model_version == MODEL_VERSION
        ]
        if not stored:
            return await self._finish(student, requester, "NO_MATCH", None, liveness_score)

        similarity = max(self.engine.similarity(live_embedding, embedding) for embedding in stored)
        result = "MATCH" if similarity >= settings.face_match_threshold else "NO_MATCH"
        return await self._finish(student, requester, result, similarity, liveness_score)

    async def delete_embeddings(self, requester: User, student_id: UUID) -> EmbeddingDeleteResponse:
        student = await self._resolve_student(requester, student_id)
        deleted = await self.repository.count_embeddings(student.id, tenant_id=student.tenant_id)
        await self.repository.delete_embeddings(student.id, tenant_id=student.tenant_id)
        await self.repository.session.commit()
        return EmbeddingDeleteResponse(deleted_count=deleted)

    async def status(self, requester: User, student_id: UUID) -> BiometricStatusResponse:
        student = await self._resolve_student(requester, student_id)
        embeddings = await self.repository.find_embeddings(student.id, tenant_id=student.tenant_id)
        current = [item for item in embeddings if item.model_version == MODEL_VERSION]
        model_version = (
            MODEL_VERSION if current else (embeddings[0].model_version if embeddings else None)
        )
        return BiometricStatusResponse(
            student_id=student.id,
            enrolled=bool(current),
            count=len(current),
            max_embeddings=settings.face_max_embeddings,
            model_version=model_version,
        )

    async def _analyses(self, frames: list[UploadFile]) -> list[FaceAnalysis]:
        self._ensure_frame_count(frames)
        images = [await decode_upload(upload) for upload in frames]
        return await asyncio.to_thread(lambda: [self.engine.analyze(image) for image in images])

    async def _resolve_student(self, requester: User, student_id: UUID) -> Student:
        student = await self.student_repository.find_by_id(student_id)
        if student is None:
            raise NotFoundException("No existe el becario solicitado")
        self._ensure_scope(requester, student.tenant_id)
        if not student.active:
            raise BadRequestException("El becario está dado de baja")
        return student

    async def _finish(
        self,
        student: Student,
        requester: User,
        result: str,
        similarity: float | None,
        liveness_score: float | None,
    ) -> VerificationResponse:
        attempt = await self._record_attempt(student, requester, result, similarity, liveness_score)
        await self.repository.session.commit()
        return VerificationResponse(
            result=result,
            similarity=similarity,
            liveness_score=liveness_score,
            model_version=MODEL_VERSION,
            attempt_id=attempt.id,
        )

    async def _record_attempt(
        self,
        student: Student,
        requester: User,
        result: str,
        similarity: float | None,
        liveness_score: float | None,
    ) -> VerificationAttempt:
        attempt = VerificationAttempt(
            tenant_id=student.tenant_id,
            student_id=student.id,
            checker_id=requester.id,
            result=result,
            similarity=similarity,
            liveness_score=liveness_score,
            model_version=MODEL_VERSION,
        )
        await self.repository.add_attempt(attempt)
        return attempt

    @staticmethod
    def _ensure_frame_count(frames: list[UploadFile]) -> None:
        if len(frames) != settings.liveness_frames:
            raise BadRequestException(f"Se requieren exactamente {settings.liveness_frames} frames")

    @staticmethod
    def _mean_liveness(analyses: list[FaceAnalysis]) -> float:
        return sum(analysis.liveness_score for analysis in analyses) / len(analyses)

    @staticmethod
    def _aggregate(embeddings: list[list[float]]) -> list[float]:
        mean = np.asarray(embeddings, dtype=np.float32).mean(axis=0)
        norm = float(np.linalg.norm(mean))
        if not np.isfinite(norm) or norm == 0.0:
            raise FacialEngineException("Empty face embedding")
        return cast(list[float], (mean / norm).tolist())

    @staticmethod
    def _ensure_scope(requester: User, tenant_id: UUID) -> None:
        if requester.role == Role.SUPERADMIN.value:
            return
        if requester.tenant_id is None or requester.tenant_id != tenant_id:
            raise ForbiddenException()
