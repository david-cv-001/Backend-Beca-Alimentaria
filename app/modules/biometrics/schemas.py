from typing import Literal
from uuid import UUID

from app.shared.schemas import CamelModel

EnrollmentMode = Literal["replace", "append"]


class EnrollmentResponse(CamelModel):
    student_id: UUID
    count: int
    model_version: str


class BiometricStatusResponse(CamelModel):
    student_id: UUID
    enrolled: bool
    count: int
    max_embeddings: int
    model_version: str | None


class VerificationResponse(CamelModel):
    result: str
    similarity: float | None
    liveness_score: float | None
    model_version: str | None
    attempt_id: UUID | None = None


class EmbeddingDeleteResponse(CamelModel):
    deleted_count: int
