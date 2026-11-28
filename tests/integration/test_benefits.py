from datetime import date

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.benefits.models import StudentAssignment
from app.modules.students.models import Student
from app.shared.types import Role
from tests.factories import (
    create_benefit_period,
    create_student,
    create_tenant,
    create_user,
    login,
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _superadmin_token(client: AsyncClient, session: AsyncSession) -> str:
    await create_user(session, role=Role.SUPERADMIN, username="superadmin")
    return await login(client, "superadmin")


async def test_capacity_endpoint_reports_active_period_and_cupo(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, folio="CAF-001", name="Cafetería Uno", capacity=100)
    period = await create_benefit_period(session, total_slots=500)

    response = await client.get(f"/api/v1/tenants/{tenant.id}/capacity", headers=_auth(token))

    assert response.status_code == 200
    assert response.json()["data"] == {
        "tenantId": str(tenant.id),
        "periodId": str(period.id),
        "periodCode": "2026-2027A",
        "capacity": 100,
        "assignedCount": 0,
        "availableSlots": 100,
        "waitlistCount": 0,
        "isOverride": False,
    }


async def test_tenant_response_includes_capacity_and_timezone(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(
        session, folio="CAF-001", name="Cafetería Uno", capacity=100, timezone="America/Mexico_City"
    )
    await create_benefit_period(session)

    response = await client.get(f"/api/v1/tenants/{tenant.id}", headers=_auth(token))

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["capacity"] == 100
    assert data["timezone"] == "America/Mexico_City"
    assert data["periodCode"] == "2026-2027A"
    assert data["availableSlots"] == 100


async def test_assign_release_and_promote_move_student_between_states(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=1)
    student = await create_student(session, tenant=tenant)
    await create_benefit_period(session)

    assigned = await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(student.id)},
    )
    assert assigned.status_code == 201
    assert assigned.json()["data"]["status"] == "ASSIGNED"

    capacity = await client.get(f"/api/v1/tenants/{tenant.id}/capacity", headers=_auth(token))
    assert capacity.json()["data"]["availableSlots"] == 0

    released = await client.delete(
        f"/api/v1/tenants/{tenant.id}/assignments/{student.id}", headers=_auth(token)
    )
    assert released.status_code == 200
    assert released.json()["data"]["status"] == "WAITLIST"

    promoted = await client.post(
        f"/api/v1/tenants/{tenant.id}/waitlist/promote",
        headers=_auth(token),
        json={},
    )
    assert promoted.status_code == 200
    assert promoted.json()["data"]["studentId"] == str(student.id)
    assert promoted.json()["data"]["status"] == "ASSIGNED"


async def test_assign_is_rejected_when_tenant_has_no_cupo(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=0)
    student = await create_student(session, tenant=tenant)
    await create_benefit_period(session)

    response = await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(student.id)},
    )

    assert response.status_code == 409
    assert response.json()["message"] == "La cafetería no tiene cupo disponible"


async def test_assign_is_rejected_when_period_slots_are_exhausted(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant_a = await create_tenant(session, folio="CAF-A", name="Cafetería A", capacity=5)
    tenant_b = await create_tenant(session, folio="CAF-B", name="Cafetería B", capacity=5)
    student_a = await create_student(
        session, tenant=tenant_a, student_number="1111111111", full_name="Becario Uno"
    )
    student_b = await create_student(
        session, tenant=tenant_b, student_number="2222222222", full_name="Becario Dos"
    )
    await create_benefit_period(session, total_slots=1)

    first = await client.post(
        f"/api/v1/tenants/{tenant_a.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(student_a.id)},
    )
    second = await client.post(
        f"/api/v1/tenants/{tenant_b.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(student_b.id)},
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["message"] == "No quedan fichas disponibles en el periodo"


async def test_checker_cannot_assign_fichas(client: AsyncClient, session: AsyncSession) -> None:
    tenant = await create_tenant(session, capacity=1)
    student = await create_student(session, tenant=tenant)
    await create_benefit_period(session)
    await create_user(session, role=Role.CHECKER, username="checker", tenant=tenant)
    token = await login(client, "checker")

    response = await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(student.id)},
    )

    assert response.status_code == 403


async def test_credential_is_normalized_masked_and_not_unique(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    first = await create_student(session, tenant=tenant, student_number="1111111111")
    second = await create_student(
        session, tenant=tenant, student_number="2222222222", full_name="Otro Becario"
    )

    for student in (first, second):
        response = await client.put(
            f"/api/v1/students/{student.id}/credential",
            headers=_auth(token),
            json={"rfid": " ab12cd "},
        )
        assert response.status_code == 200
        assert response.json()["data"]["rfidMasked"] == "**12CD"

    stored = (await session.scalars(select(Student.rfid))).all()
    assert stored == ["AB12CD", "AB12CD"]

    student_response = await client.get(f"/api/v1/students/{first.id}", headers=_auth(token))
    assert student_response.json()["data"]["rfidMasked"] == "**12CD"
    assert "AB12CD" not in student_response.text


async def test_students_filter_by_assignment_status(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=2)
    assigned_student = await create_student(session, tenant=tenant, student_number="1111111111")
    waitlisted_student = await create_student(
        session, tenant=tenant, student_number="2222222222", full_name="Becario Dos"
    )
    await create_benefit_period(session)

    await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(assigned_student.id)},
    )
    await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(waitlisted_student.id)},
    )
    await client.delete(
        f"/api/v1/tenants/{tenant.id}/assignments/{waitlisted_student.id}",
        headers=_auth(token),
    )

    assigned = await client.get(
        "/api/v1/students", headers=_auth(token), params={"assignmentStatus": "ASSIGNED"}
    )
    waitlist = await client.get(
        "/api/v1/students", headers=_auth(token), params={"assignmentStatus": "WAITLIST"}
    )

    assert [item["id"] for item in assigned.json()["data"]] == [str(assigned_student.id)]
    assert [item["id"] for item in waitlist.json()["data"]] == [str(waitlisted_student.id)]

    assignments = (await session.scalars(select(StudentAssignment.status))).all()
    assert sorted(assignments) == ["ASSIGNED", "WAITLIST"]


async def test_program_code_is_validated_and_exposed(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)

    created = await client.post(
        "/api/v1/students",
        headers=_auth(token),
        json={
            "studentNumber": "1234567890",
            "fullName": "Becario de Prueba",
            "tenantId": str(tenant.id),
            "programCode": "le03",
        },
    )
    assert created.status_code == 201
    assert created.json()["data"]["programCode"] == "LE03"
    assert "programName" not in created.json()["data"]

    invalid = await client.post(
        "/api/v1/students",
        headers=_auth(token),
        json={
            "studentNumber": "9999999999",
            "fullName": "Otro Becario",
            "tenantId": str(tenant.id),
            "programCode": "XX99",
        },
    )
    assert invalid.status_code == 400


async def test_period_capacity_override_can_change_and_be_cleared(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=100)
    period = await create_benefit_period(session)
    url = f"/api/v1/tenants/{tenant.id}/periods/{period.id}/capacity"

    first = await client.put(url, headers=_auth(token), json={"capacity": 120})
    assert first.status_code == 200
    assert first.json()["data"]["capacity"] == 120
    assert first.json()["data"]["availableSlots"] == 120
    assert first.json()["data"]["isOverride"] is True

    second = await client.put(url, headers=_auth(token), json={"capacity": 80})
    assert second.status_code == 200
    assert second.json()["data"]["capacity"] == 80
    assert second.json()["data"]["availableSlots"] == 80

    cleared = await client.delete(url, headers=_auth(token))
    assert cleared.status_code == 200
    assert cleared.json()["data"]["capacity"] == 100
    assert cleared.json()["data"]["isOverride"] is False

    invalid = await client.put(url, headers=_auth(token), json={"capacity": -1})
    assert invalid.status_code == 400


async def test_assignment_uses_period_capacity_not_tenant_default(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=5)
    first = await create_student(session, tenant=tenant, student_number="1111111111")
    second = await create_student(
        session, tenant=tenant, student_number="2222222222", full_name="Becario Dos"
    )
    period = await create_benefit_period(session)

    override = await client.put(
        f"/api/v1/tenants/{tenant.id}/periods/{period.id}/capacity",
        headers=_auth(token),
        json={"capacity": 1},
    )
    assert override.status_code == 200

    first_response = await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(first.id)},
    )
    second_response = await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(second.id)},
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["message"] == "La cafetería no tiene cupo disponible"


async def test_capacity_can_be_queried_for_a_specific_period(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=100)
    await create_benefit_period(session, code="2026-2027A")
    next_period = await create_benefit_period(
        session,
        code="2026-2027B",
        active=False,
        start_date=date(2027, 2, 1),
        end_date=date(2027, 6, 30),
    )

    response = await client.put(
        f"/api/v1/tenants/{tenant.id}/periods/{next_period.id}/capacity",
        headers=_auth(token),
        json={"capacity": 80},
    )
    assert response.status_code == 200

    active = await client.get(f"/api/v1/tenants/{tenant.id}/capacity", headers=_auth(token))
    specific = await client.get(
        f"/api/v1/tenants/{tenant.id}/capacity",
        headers=_auth(token),
        params={"periodId": str(next_period.id)},
    )

    assert active.json()["data"]["capacity"] == 100
    assert active.json()["data"]["isOverride"] is False
    assert specific.json()["data"]["capacity"] == 80
    assert specific.json()["data"]["periodCode"] == "2026-2027B"
    assert specific.json()["data"]["isOverride"] is True


async def test_checker_cannot_change_period_capacity(
    client: AsyncClient, session: AsyncSession
) -> None:
    tenant = await create_tenant(session, capacity=1)
    period = await create_benefit_period(session)
    await create_user(session, role=Role.CHECKER, username="checker", tenant=tenant)
    token = await login(client, "checker")

    response = await client.put(
        f"/api/v1/tenants/{tenant.id}/periods/{period.id}/capacity",
        headers=_auth(token),
        json={"capacity": 120},
    )

    assert response.status_code == 403
