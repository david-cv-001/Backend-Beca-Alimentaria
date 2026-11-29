from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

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


async def test_search_matches_student_number_name_and_credential(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=10)
    first = await create_student(
        session,
        tenant=tenant,
        student_number="2024-0001",
        full_name="Ana García",
        rfid="AB12CD",
    )
    second = await create_student(
        session,
        tenant=tenant,
        student_number="2025-0002",
        full_name="Luis Pérez",
        rfid="AB12CD",
    )
    await create_student(
        session,
        tenant=tenant,
        student_number="2026-0003",
        full_name="Marta Soto",
        rfid="ZZ99",
    )
    await create_benefit_period(session)

    by_number = await client.get(
        "/api/v1/students", headers=_auth(token), params={"search": "2024-0001"}
    )
    by_name = await client.get(
        "/api/v1/students", headers=_auth(token), params={"search": "garcía"}
    )
    by_rfid = await client.get(
        "/api/v1/students", headers=_auth(token), params={"search": " ab12cd "}
    )

    assert [item["id"] for item in by_number.json()["data"]] == [str(first.id)]
    assert [item["id"] for item in by_name.json()["data"]] == [str(first.id)]
    assert [item["id"] for item in by_rfid.json()["data"]] == [
        str(first.id),
        str(second.id),
    ]
    assert by_rfid.json()["pagination"]["totalElements"] == 2
    assert "AB12CD" not in by_rfid.text


async def test_search_finds_credential_with_any_number_of_leading_zeros(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    student = await create_student(
        session, tenant=tenant, student_number="3333333333", full_name="Credencial Ceros"
    )
    await create_benefit_period(session)

    credential = await client.put(
        f"/api/v1/students/{student.id}/credential",
        headers=_auth(token),
        json={"rfid": "0003781802"},
    )
    assert credential.status_code == 200
    assert credential.json()["data"]["rfidMasked"] == "***1802"

    for term in ("0003781802", "3781802", "00003781802"):
        response = await client.get(
            "/api/v1/students", headers=_auth(token), params={"search": term}
        )
        assert [item["id"] for item in response.json()["data"]] == [str(student.id)]


async def test_search_escapes_sql_wildcards(client: AsyncClient, session: AsyncSession) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session)
    literal = await create_student(
        session,
        tenant=tenant,
        student_number="100%200",
        full_name="Comodín _",
    )
    await create_benefit_period(session)

    for term in ("%", "_"):
        response = await client.get(
            "/api/v1/students", headers=_auth(token), params={"search": term}
        )
        assert [item["id"] for item in response.json()["data"]] == [str(literal.id)]


async def test_unassigned_filter_returns_only_students_without_ficha(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = await _superadmin_token(client, session)
    tenant = await create_tenant(session, capacity=10)
    assigned = await create_student(
        session, tenant=tenant, student_number="1111111111", full_name="Con Ficha"
    )
    unassigned = await create_student(
        session, tenant=tenant, student_number="2222222222", full_name="Sin Ficha"
    )
    await create_benefit_period(session)

    created = await client.post(
        f"/api/v1/tenants/{tenant.id}/assignments",
        headers=_auth(token),
        json={"studentId": str(assigned.id)},
    )
    assert created.status_code == 201

    response = await client.get(
        "/api/v1/students", headers=_auth(token), params={"assignmentStatus": "UNASSIGNED"}
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [str(unassigned.id)]
    assert response.json()["pagination"]["totalElements"] == 1
