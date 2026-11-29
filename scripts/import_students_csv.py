"""Importa el CSV de alumnos a ``students``.

El archivo debe tener las columnas ``matricula,nombres,licenciatura,rfid``.
Las matrículas con ``_`` se normalizan a ``-`` para cumplir el patrón de
``studentNumber``. Los RFID repetidos se conservan: la credencial no es única.

Idempotente: si el becario ya existe en la cafetería, se omite.
Ejecución:
    uv run python scripts/import_students_csv.py "/ruta/alumnos.csv"
"""

import argparse
import asyncio
import csv
import re
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.modules.benefits.models import BenefitPeriod
from app.modules.students.constants import PROGRAM_CODES, normalize_rfid
from app.modules.students.models import Student
from app.modules.tenants.models import Tenant

TENANT_FOLIO = "CAF-001"
TENANT_NAME = "Cafetería Central"
TENANT_REPRESENTATIVE = "Laura Méndez"
TENANT_CAPACITY = 100
PERIOD_CODE = "2026-1"
STUDENT_NUMBER_RE = re.compile(r"[A-Za-z0-9-]{3,30}")


def _clean_name(value: str, row_number: int) -> str:
    name = " ".join(value.split())
    if len(name) < 3 or len(name) > 120:
        raise ValueError(f"Fila {row_number}: nombre con longitud inválida: {name!r}")
    if any(not (char.isalpha() or char.isspace() or char in ".'-") for char in name):
        raise ValueError(f"Fila {row_number}: nombre con caracteres inválidos: {name!r}")
    return name


def _parse_row(row: list[str], row_number: int) -> tuple[str, str, str, str | None]:
    student_number = row[0].strip().replace("_", "-")
    if STUDENT_NUMBER_RE.fullmatch(student_number) is None:
        raise ValueError(f"Fila {row_number}: matrícula inválida: {student_number!r}")

    program_code = row[2].strip().upper()
    if program_code not in PROGRAM_CODES:
        raise ValueError(f"Fila {row_number}: licenciatura desconocida: {program_code!r}")

    raw_rfid = row[3].strip()
    rfid = None if raw_rfid.upper() == "NULL" or not raw_rfid else normalize_rfid(raw_rfid)
    return student_number, _clean_name(row[1], row_number), program_code, rfid


async def _ensure_tenant(session: AsyncSession) -> Tenant:
    tenant = await session.scalar(
        select(Tenant).where(func.lower(Tenant.folio) == TENANT_FOLIO.lower())
    )
    if tenant is None:
        tenant = Tenant(
            folio=TENANT_FOLIO,
            name=TENANT_NAME,
            representative=TENANT_REPRESENTATIVE,
            capacity=TENANT_CAPACITY,
            active=True,
        )
        session.add(tenant)
        await session.flush()
    return tenant


async def _ensure_period(session: AsyncSession) -> BenefitPeriod:
    period = await session.scalar(select(BenefitPeriod).where(BenefitPeriod.code == PERIOD_CODE))
    if period is None:
        period = BenefitPeriod(
            code=PERIOD_CODE,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            total_slots=TENANT_CAPACITY,
            active=True,
        )
        session.add(period)
        await session.flush()
    return period


async def import_csv(csv_path: Path) -> None:
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        if header != ["matricula", "nombres", "licenciatura", "rfid"]:
            raise ValueError(f"Cabecera inesperada: {header}")
        rows = list(reader)

    async with AsyncSessionLocal() as session:
        tenant = await _ensure_tenant(session)
        period = await _ensure_period(session)

        existing = set(
            (
                await session.scalars(
                    select(Student.student_number).where(Student.tenant_id == tenant.id)
                )
            ).all()
        )

        to_insert: list[Student] = []
        for row_number, row in enumerate(rows, start=2):
            if len(row) != 4:
                raise ValueError(f"Fila {row_number}: se esperaban 4 columnas, hay {len(row)}")
            student_number, full_name, program_code, rfid = _parse_row(row, row_number)
            if student_number in existing:
                continue
            existing.add(student_number)
            to_insert.append(
                Student(
                    tenant_id=tenant.id,
                    student_number=student_number,
                    full_name=full_name,
                    program_code=program_code,
                    rfid=rfid,
                    active=True,
                )
            )

        session.add_all(to_insert)
        await session.commit()

    print(f"Cafetería: {TENANT_FOLIO} ({tenant.id})")
    print(f"Periodo: {PERIOD_CODE} ({period.id})")
    print(f"Filas leídas: {len(rows)}")
    print(f"Becarios insertados: {len(to_insert)}")
    print(f"Becarios ya existentes: {len(rows) - len(to_insert)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path, help="Ruta al archivo alumnos.csv")
    args = parser.parse_args()
    asyncio.run(import_csv(args.csv_path))


if __name__ == "__main__":
    main()
