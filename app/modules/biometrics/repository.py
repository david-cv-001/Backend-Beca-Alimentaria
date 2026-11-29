from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.biometrics.models import FaceEmbedding, VerificationAttempt


class BiometricsRepository:
    """Acceso a embeddings y auditoría.

    Toda consulta recibe ``tenant_id`` desde el servicio; nunca se toma del payload.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_embeddings(self, student_id: UUID, *, tenant_id: UUID) -> list[FaceEmbedding]:
        stmt = select(FaceEmbedding).where(
            FaceEmbedding.student_id == student_id,
            FaceEmbedding.tenant_id == tenant_id,
        )
        return list(await self.session.scalars(stmt))

    async def count_embeddings(
        self, student_id: UUID, *, tenant_id: UUID, model_version: str | None = None
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(FaceEmbedding)
            .where(
                FaceEmbedding.student_id == student_id,
                FaceEmbedding.tenant_id == tenant_id,
            )
        )
        if model_version is not None:
            stmt = stmt.where(FaceEmbedding.model_version == model_version)
        return await self.session.scalar(stmt) or 0

    async def find_all_embeddings(
        self, *, tenant_id: UUID, exclude_student_id: UUID | None = None
    ) -> list[FaceEmbedding]:
        stmt = select(FaceEmbedding).where(FaceEmbedding.tenant_id == tenant_id)
        if exclude_student_id is not None:
            stmt = stmt.where(FaceEmbedding.student_id != exclude_student_id)
        return list(await self.session.scalars(stmt))

    async def add_embeddings(self, embeddings: list[FaceEmbedding]) -> None:
        self.session.add_all(embeddings)
        await self.session.flush()

    async def delete_embeddings(self, student_id: UUID, *, tenant_id: UUID) -> None:
        await self.session.execute(
            delete(FaceEmbedding).where(
                FaceEmbedding.student_id == student_id,
                FaceEmbedding.tenant_id == tenant_id,
            )
        )

    async def add_attempt(self, attempt: VerificationAttempt) -> None:
        self.session.add(attempt)
        await self.session.flush()
