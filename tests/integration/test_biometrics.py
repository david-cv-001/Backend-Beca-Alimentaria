from collections.abc import Sequence
from uuid import UUID

import cv2
import numpy as np
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.biometrics import engine as engine_module
from app.modules.biometrics.constants import EMBEDDING_DIM
from app.modules.biometrics.engine import FaceAnalysis
from app.modules.biometrics.errors import FaceNotDetectedException, FacialEngineException
from app.modules.biometrics.models import FaceEmbedding, VerificationAttempt
from app.shared.types import Role
from tests.factories import create_student, create_tenant, create_user, login

MODEL_VERSION = "sface-2021dec-v1"


def _unit_embedding(index: int = 0) -> list[float]:
    values = [0.0] * EMBEDDING_DIM
    values[index] = 1.0
    return values


class FakeEngine:
    """Motor determinista: evita depender de los ONNX en los tests de API."""

    def __init__(
        self,
        embedding: Sequence[float] | None = None,
        liveness: float = 1.0,
        raise_no_face: bool = False,
        raise_engine_error: bool = False,
    ) -> None:
        self.embedding = list(embedding) if embedding is not None else _unit_embedding()
        self.liveness = liveness
        self.raise_no_face = raise_no_face
        self.raise_engine_error = raise_engine_error

    @property
    def is_loaded(self) -> bool:
        return True

    def analyze(self, frame: np.ndarray) -> FaceAnalysis:
        if self.raise_engine_error:
            raise FacialEngineException()
        if self.raise_no_face:
            raise FaceNotDetectedException()
        return FaceAnalysis(embedding=list(self.embedding), liveness_score=self.liveness)

    @staticmethod
    def similarity(reference: Sequence[float], candidate: Sequence[float]) -> float:
        left = np.asarray(reference, dtype=np.float32)
        right = np.asarray(candidate, dtype=np.float32)
        return float(np.dot(left, right) / (np.linalg.norm(left) * np.linalg.norm(right)))


@pytest.fixture
def fake_engine(monkeypatch: pytest.MonkeyPatch) -> FakeEngine:
    engine = FakeEngine()
    monkeypatch.setattr(engine_module, "_engine", engine)
    return engine


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _superadmin_token(client: AsyncClient, session: AsyncSession) -> str:
    await create_user(session, role=Role.SUPERADMIN, username="superadmin")
    return await login(client, "superadmin")


def _frames(
    count: int = 5, content_type: str = "image/png"
) -> list[tuple[str, tuple[str, bytes, str]]]:
    ok, buffer = cv2.imencode(".png", np.zeros((48, 48, 3), dtype=np.uint8))
    assert ok
    return [
        ("frames", (f"frame{index}.png", buffer.tobytes(), content_type)) for index in range(count)
    ]


async def _stored_count(session: AsyncSession, student_id: UUID) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(FaceEmbedding)
            .where(FaceEmbedding.student_id == student_id)
        )
        or 0
    )


async def test_enroll_stores_five_embeddings_and_replaces_previous(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    url = f"/api/v1/biometrics/students/{student.id}/enrollments"

    first = await client.post(url, headers=_auth(token), files=_frames())
    assert first.status_code == 201
    assert first.json()["data"] == {
        "studentId": str(student.id),
        "count": 5,
        "modelVersion": MODEL_VERSION,
    }
    assert await _stored_count(session, student.id) == 5

    fake_engine.embedding = _unit_embedding(1)
    second = await client.post(url, headers=_auth(token), files=_frames())
    assert second.status_code == 201
    assert await _stored_count(session, student.id) == 5


async def test_status_reports_enrollment_for_current_model(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    base = f"/api/v1/biometrics/students/{student.id}"

    before = await client.get(f"{base}/status", headers=_auth(token))
    assert before.json()["data"] == {
        "studentId": str(student.id),
        "enrolled": False,
        "count": 0,
        "maxEmbeddings": 15,
        "modelVersion": None,
    }

    enrolled = await client.post(f"{base}/enrollments", headers=_auth(token), files=_frames())
    assert enrolled.status_code == 201

    after = await client.get(f"{base}/status", headers=_auth(token))
    assert after.json()["data"] == {
        "studentId": str(student.id),
        "enrolled": True,
        "count": 5,
        "maxEmbeddings": 15,
        "modelVersion": MODEL_VERSION,
    }


async def test_verify_match_returns_result_and_audits_attempt(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    base = f"/api/v1/biometrics/students/{student.id}"

    assert (
        await client.post(f"{base}/enrollments", headers=_auth(token), files=_frames())
    ).status_code == 201

    response = await client.post(f"{base}/verifications", headers=_auth(token), files=_frames())
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["result"] == "MATCH"
    assert data["similarity"] == pytest.approx(1.0)
    assert data["livenessScore"] == 1.0
    assert data["modelVersion"] == MODEL_VERSION

    attempt = await session.scalar(
        select(VerificationAttempt).where(VerificationAttempt.student_id == student.id)
    )
    assert attempt is not None
    assert attempt.result == "MATCH"
    assert attempt.similarity == pytest.approx(1.0)
    assert attempt.checker_id is not None


async def test_verify_no_match_when_similarity_is_below_threshold(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    base = f"/api/v1/biometrics/students/{student.id}"

    assert (
        await client.post(f"{base}/enrollments", headers=_auth(token), files=_frames())
    ).status_code == 201
    fake_engine.embedding = _unit_embedding(1)

    response = await client.post(f"{base}/verifications", headers=_auth(token), files=_frames())
    assert response.status_code == 200
    assert response.json()["data"]["result"] == "NO_MATCH"
    assert response.json()["data"]["similarity"] == pytest.approx(0.0)

    attempt = await session.scalar(
        select(VerificationAttempt).where(VerificationAttempt.student_id == student.id)
    )
    assert attempt is not None
    assert attempt.result == "NO_MATCH"


async def test_verify_reports_liveness_and_no_face_without_http_error(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    url = f"/api/v1/biometrics/students/{student.id}/verifications"

    fake_engine.liveness = -1.0
    liveness = await client.post(url, headers=_auth(token), files=_frames())
    assert liveness.status_code == 200
    assert liveness.json()["data"]["result"] == "LIVENESS_FAILED"
    assert liveness.json()["data"]["livenessScore"] == -1.0

    fake_engine.raise_no_face = True
    no_face = await client.post(url, headers=_auth(token), files=_frames())
    assert no_face.status_code == 200
    assert no_face.json()["data"]["result"] == "NO_FACE"
    assert no_face.json()["data"]["similarity"] is None

    results = (await session.scalars(select(VerificationAttempt.result))).all()
    assert set(results) == {"LIVENESS_FAILED", "NO_FACE"}


async def test_delete_embeddings_is_idempotent(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    base = f"/api/v1/biometrics/students/{student.id}"

    assert (
        await client.post(f"{base}/enrollments", headers=_auth(token), files=_frames())
    ).status_code == 201

    first = await client.delete(f"{base}/embeddings", headers=_auth(token))
    assert first.status_code == 200
    assert first.json()["data"] == {"deletedCount": 5}
    assert await _stored_count(session, student.id) == 0

    second = await client.delete(f"{base}/embeddings", headers=_auth(token))
    assert second.json()["data"] == {"deletedCount": 0}


async def test_checker_can_verify_but_cannot_enroll(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    await create_user(session, role=Role.CHECKER, username="checker", tenant=tenant)
    token = await login(client, "checker")
    base = f"/api/v1/biometrics/students/{student.id}"

    verify = await client.post(f"{base}/verifications", headers=_auth(token), files=_frames())
    enroll = await client.post(f"{base}/enrollments", headers=_auth(token), files=_frames())
    delete = await client.delete(f"{base}/embeddings", headers=_auth(token))

    assert verify.status_code == 200
    assert enroll.status_code == 403
    assert delete.status_code == 403


async def test_admin_cannot_touch_student_from_another_tenant(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    tenant = await create_tenant(session)
    other = await create_tenant(session, folio="CAF-002", name="Cafetería Dos")
    student = await create_student(session, tenant=tenant)
    await create_user(session, role=Role.ADMIN, username="admin", tenant=other)
    token = await login(client, "admin")

    response = await client.post(
        f"/api/v1/biometrics/students/{student.id}/enrollments",
        headers=_auth(token),
        files=_frames(),
    )

    assert response.status_code == 403


async def test_invalid_frames_are_rejected(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    url = f"/api/v1/biometrics/students/{student.id}/verifications"

    too_few = await client.post(url, headers=_auth(token), files=_frames(4))
    assert too_few.status_code == 400
    assert "5 frames" in too_few.json()["message"]

    wrong_type = await client.post(
        url, headers=_auth(token), files=_frames(content_type="text/plain")
    )
    assert wrong_type.status_code == 400


async def test_enroll_rejects_low_liveness_without_storing_embeddings(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    fake_engine.liveness = -1.0
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)

    response = await client.post(
        f"/api/v1/biometrics/students/{student.id}/enrollments",
        headers=_auth(token),
        files=_frames(),
    )

    assert response.status_code == 400
    assert await _stored_count(session, student.id) == 0


async def test_engine_failure_responds_503_and_audits_error(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    fake_engine.raise_engine_error = True
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)

    response = await client.post(
        f"/api/v1/biometrics/students/{student.id}/verifications",
        headers=_auth(token),
        files=_frames(),
    )

    assert response.status_code == 503
    attempt = await session.scalar(
        select(VerificationAttempt).where(VerificationAttempt.student_id == student.id)
    )
    assert attempt is not None
    assert attempt.result == "ERROR"


async def test_enroll_append_adds_samples_without_replacing(
    client: AsyncClient, session: AsyncSession, fake_engine: FakeEngine
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    url = f"/api/v1/biometrics/students/{student.id}/enrollments"

    first = await client.post(url, headers=_auth(token), files=_frames())
    assert first.status_code == 201
    assert first.json()["data"]["count"] == 5

    fake_engine.embedding = _unit_embedding(1)
    appended = await client.post(
        url, headers=_auth(token), files=_frames(), data={"mode": "append"}
    )
    assert appended.status_code == 201
    assert appended.json()["data"]["count"] == 10
    assert await _stored_count(session, student.id) == 10

    verify_url = f"/api/v1/biometrics/students/{student.id}/verifications"
    fake_engine.embedding = _unit_embedding(0)
    match_old = await client.post(verify_url, headers=_auth(token), files=_frames())
    assert match_old.json()["data"]["result"] == "MATCH"

    fake_engine.embedding = _unit_embedding(1)
    match_new = await client.post(verify_url, headers=_auth(token), files=_frames())
    assert match_new.json()["data"]["result"] == "MATCH"


async def test_enroll_append_rejects_when_exceeding_max(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "face_max_embeddings", 5)
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(session, tenant=tenant)
    url = f"/api/v1/biometrics/students/{student.id}/enrollments"

    assert (await client.post(url, headers=_auth(token), files=_frames())).status_code == 201

    response = await client.post(
        url, headers=_auth(token), files=_frames(), data={"mode": "append"}
    )
    assert response.status_code == 400
    assert "máximo" in response.json()["message"]
    assert await _stored_count(session, student.id) == 5
