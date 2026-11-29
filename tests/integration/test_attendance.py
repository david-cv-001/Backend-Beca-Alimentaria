from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance import service as attendance_service_module
from app.modules.attendance.models import MealAttendance
from app.modules.benefits.models import StudentAssignment
from app.modules.biometrics import engine as engine_module
from app.modules.biometrics.constants import EMBEDDING_DIM
from app.modules.biometrics.engine import FaceAnalysis
from app.modules.biometrics.errors import FaceNotDetectedException
from app.shared.types import Role
from tests.factories import create_benefit_period, create_student, create_tenant, create_user, login

MODEL_VERSION = "sface-2021dec-v1"


def _unit_embedding(index: int = 0) -> list[float]:
    values = [0.0] * EMBEDDING_DIM
    values[index] = 1.0
    return values


class FakeEngine:
    def __init__(self, embedding: list[float] | None = None, liveness: float = 1.0) -> None:
        self.embedding = list(embedding) if embedding is not None else _unit_embedding()
        self.liveness = liveness
        self.raise_no_face = False

    @property
    def is_loaded(self) -> bool:
        return True

    def analyze(self, frame: np.ndarray) -> FaceAnalysis:
        if self.raise_no_face:
            raise FaceNotDetectedException()
        return FaceAnalysis(embedding=list(self.embedding), liveness_score=self.liveness)

    @staticmethod
    def similarity(reference: list[float], candidate: list[float]) -> float:
        left = np.asarray(reference, dtype=np.float32)
        right = np.asarray(candidate, dtype=np.float32)
        return float(np.dot(left, right) / (np.linalg.norm(left) * np.linalg.norm(right)))


class _FixedDateTime(datetime):
    fixed_now = datetime(2026, 11, 29, 8, 30, 0, tzinfo=ZoneInfo("UTC"))

    @classmethod
    def now(cls, tz: ZoneInfo | None = None) -> "_FixedDateTime":  # type: ignore[override]
        value = cls.fixed_now
        if tz is not None:
            return cls.fromtimestamp(value.timestamp(), tz=tz)
        return cls.fromtimestamp(value.timestamp())


@pytest.fixture
def fake_engine(monkeypatch: pytest.MonkeyPatch) -> FakeEngine:
    engine = FakeEngine()
    monkeypatch.setattr(engine_module, "_engine", engine)
    return engine


@pytest.fixture
def fixed_breakfast_time(monkeypatch: pytest.MonkeyPatch) -> None:
    # 08:30 in America/Mexico_City (UTC-6 in Nov) => 14:30 UTC
    _FixedDateTime.fixed_now = datetime(2026, 11, 29, 14, 30, 0, tzinfo=ZoneInfo("UTC"))
    monkeypatch.setattr(attendance_service_module, "datetime", _FixedDateTime)


@pytest.fixture
def fixed_after_lunch_time(monkeypatch: pytest.MonkeyPatch) -> None:
    # 16:30 in America/Mexico_City => 22:30 UTC
    _FixedDateTime.fixed_now = datetime(2026, 11, 29, 22, 30, 0, tzinfo=ZoneInfo("UTC"))
    monkeypatch.setattr(attendance_service_module, "datetime", _FixedDateTime)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _superadmin_token(client: AsyncClient, session: AsyncSession) -> str:
    await create_user(session, role=Role.SUPERADMIN, username="superadmin")
    return await login(client, "superadmin")


def _frames(count: int = 5) -> list[tuple[str, tuple[str, bytes, str]]]:
    ok, buffer = cv2.imencode(".png", np.zeros((48, 48, 3), dtype=np.uint8))
    assert ok
    return [("frames", (f"frame{i}.png", buffer.tobytes(), "image/png")) for i in range(count)]


async def _enroll_student(
    client: AsyncClient,
    token: str,
    student_id: UUID,
    frames: list[tuple[str, tuple[str, bytes, str]]] | None = None,
) -> None:
    response = await client.post(
        f"/api/v1/biometrics/students/{student_id}/enrollments",
        headers=_auth(token),
        files=frames or _frames(),
    )
    assert response.status_code == 201, response.text


async def _assign_student(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    student_id: UUID,
    period_id: UUID,
    status: str = "ASSIGNED",
) -> StudentAssignment:
    assignment = StudentAssignment(
        tenant_id=tenant_id,
        student_id=student_id,
        benefit_period_id=period_id,
        status=status,
        absence_count=0,
    )
    session.add(assignment)
    await session.flush()
    return assignment


async def test_check_in_match_creates_attendance(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    fixed_breakfast_time: None,
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    period = await create_benefit_period(session)
    student = await create_student(session, tenant=tenant)
    await _assign_student(session, tenant_id=tenant.id, student_id=student.id, period_id=period.id)
    await _enroll_student(client, token, student.id)

    response = await client.post(
        f"/api/v1/tenants/{tenant.id}/meal-attendances/check-in",
        headers=_auth(token),
        data={"studentId": str(student.id)},
        files=_frames(),
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["verificationResult"] == "MATCH"
    assert data["attendance"]["status"] == "ATTENDED"
    assert data["attendance"]["mealType"] == "BREAKFAST"
    assert data["attendance"]["studentId"] == str(student.id)

    count = await session.scalar(
        select(func.count())
        .select_from(MealAttendance)
        .where(MealAttendance.student_id == student.id)
    )
    assert count == 1


async def test_check_in_non_match_does_not_create_attendance(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    fixed_breakfast_time: None,
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    period = await create_benefit_period(session)
    student = await create_student(session, tenant=tenant)
    await _assign_student(session, tenant_id=tenant.id, student_id=student.id, period_id=period.id)
    await _enroll_student(client, token, student.id)
    fake_engine.embedding = _unit_embedding(1)

    response = await client.post(
        f"/api/v1/tenants/{tenant.id}/meal-attendances/check-in",
        headers=_auth(token),
        data={"studentId": str(student.id)},
        files=_frames(),
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["verificationResult"] == "NO_MATCH"
    assert data["attendance"] is None
    count = await session.scalar(
        select(func.count())
        .select_from(MealAttendance)
        .where(MealAttendance.student_id == student.id)
    )
    assert count == 0


async def test_check_in_ambiguous_rfid_returns_409(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    fixed_breakfast_time: None,
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    await create_benefit_period(session)
    await create_student(
        session, tenant=tenant, student_number="111", full_name="A Uno", rfid="ABC123"
    )
    await create_student(
        session, tenant=tenant, student_number="222", full_name="B Dos", rfid="ABC123"
    )

    response = await client.post(
        f"/api/v1/tenants/{tenant.id}/meal-attendances/check-in",
        headers=_auth(token),
        data={"rfid": "ABC123"},
        files=_frames(),
    )

    assert response.status_code == 409, response.text
    body = response.json()
    assert body["message"] == "AMBIGUOUS_CREDENTIAL"
    assert len(body["candidates"]) == 2


async def test_check_in_outside_window_returns_409(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 11:30 local, between breakfast_end 10:00 and lunch_start 13:00
    _FixedDateTime.fixed_now = datetime(2026, 11, 29, 17, 30, 0, tzinfo=ZoneInfo("UTC"))
    monkeypatch.setattr(attendance_service_module, "datetime", _FixedDateTime)
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    period = await create_benefit_period(session)
    student = await create_student(session, tenant=tenant)
    await _assign_student(session, tenant_id=tenant.id, student_id=student.id, period_id=period.id)

    response = await client.post(
        f"/api/v1/tenants/{tenant.id}/meal-attendances/check-in",
        headers=_auth(token),
        data={"studentId": str(student.id)},
        files=_frames(),
    )

    assert response.status_code == 409, response.text
    assert "Fuera de ventana" in response.json()["message"]


async def test_check_in_duplicate_returns_409(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    fixed_breakfast_time: None,
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    period = await create_benefit_period(session)
    student = await create_student(session, tenant=tenant)
    await _assign_student(session, tenant_id=tenant.id, student_id=student.id, period_id=period.id)
    await _enroll_student(client, token, student.id)
    url = f"/api/v1/tenants/{tenant.id}/meal-attendances/check-in"
    payload = {"studentId": str(student.id)}

    first = await client.post(url, headers=_auth(token), data=payload, files=_frames())
    assert first.status_code == 200
    second = await client.post(url, headers=_auth(token), data=payload, files=_frames())
    assert second.status_code == 409


async def test_justify_absent_decrements_absence_count_without_reactivation(
    client: AsyncClient,
    session: AsyncSession,
    fixed_breakfast_time: None,
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    period = await create_benefit_period(session)
    student = await create_student(session, tenant=tenant)
    assignment = await _assign_student(
        session, tenant_id=tenant.id, student_id=student.id, period_id=period.id
    )
    assignment.absence_count = 2
    await session.flush()

    attendance = MealAttendance(
        tenant_id=tenant.id,
        student_id=student.id,
        benefit_period_id=period.id,
        assignment_id=assignment.id,
        meal_type="BREAKFAST",
        service_date=date(2026, 11, 28),
        status="ABSENT",
        source="SYSTEM",
    )
    session.add(attendance)
    await session.flush()

    response = await client.patch(
        f"/api/v1/meal-attendances/{attendance.id}/justify",
        headers=_auth(token),
        json={"justificationNote": "Cita médica"},
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "JUSTIFIED"
    assert data["justificationNote"] == "Cita médica"

    await session.refresh(assignment)
    assert assignment.absence_count == 1
    assert assignment.status == "ASSIGNED"


async def test_close_windows_creates_absences_revokes_and_promotes_fifo(
    client: AsyncClient,
    session: AsyncSession,
    fixed_after_lunch_time: None,
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, timezone="America/Mexico_City")
    period = await create_benefit_period(session, absence_limit=6)
    student_a = await create_student(session, tenant=tenant, student_number="A001", full_name="A")
    student_b = await create_student(session, tenant=tenant, student_number="B002", full_name="B")
    assigned = await _assign_student(
        session, tenant_id=tenant.id, student_id=student_a.id, period_id=period.id
    )
    assigned.absence_count = 5
    waitlist = await _assign_student(
        session,
        tenant_id=tenant.id,
        student_id=student_b.id,
        period_id=period.id,
        status="WAITLIST",
    )
    # make capacity allow promotion: tenant.capacity 0 means unlimited in benefits logic? check
    tenant.capacity = 10
    await session.flush()

    response = await client.post(
        "/api/v1/internal/attendance/windows/close",
        headers=_auth(token),
        json={"tenantId": str(tenant.id), "serviceDate": "2026-11-29", "mealType": "BREAKFAST"},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["processedWindows"] == 1
    assert data["absencesCreated"] == 1
    assert data["revokedAssignments"] == 1
    assert data["promotedAssignments"] == 1

    await session.refresh(assigned)
    await session.refresh(waitlist)
    assert assigned.status == "REVOKED"
    assert assigned.absence_count == 6
    assert assigned.revoked_reason == "SIX_ABSENCES"
    assert waitlist.status == "ASSIGNED"
    assert waitlist.absence_count == 0

    # idempotent
    second = await client.post(
        "/api/v1/internal/attendance/windows/close",
        headers=_auth(token),
        json={"tenantId": str(tenant.id), "serviceDate": "2026-11-29", "mealType": "BREAKFAST"},
    )
    assert second.status_code == 200
    assert second.json()["data"]["processedWindows"] == 0
