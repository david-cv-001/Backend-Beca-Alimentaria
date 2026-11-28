from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.benefits.models import BenefitPeriod, StudentAssignment, TenantPeriodCapacity


class BenefitRepository:
    """Acceso a periodos, fichas y contadores de cupo."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_periods(self) -> list[BenefitPeriod]:
        result = await self.session.scalars(select(BenefitPeriod).order_by(BenefitPeriod.code))
        return list(result)

    async def get_active_period(self, *, for_update: bool = False) -> BenefitPeriod | None:
        stmt = select(BenefitPeriod).where(BenefitPeriod.active.is_(True))
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def find_period(
        self, period_id: UUID, *, for_update: bool = False
    ) -> BenefitPeriod | None:
        if not for_update:
            return await self.session.get(BenefitPeriod, period_id)
        stmt = select(BenefitPeriod).where(BenefitPeriod.id == period_id).with_for_update()
        return await self.session.scalar(stmt)

    async def find_capacity(
        self, tenant_id: UUID, period_id: UUID, *, for_update: bool = False
    ) -> TenantPeriodCapacity | None:
        stmt = select(TenantPeriodCapacity).where(
            TenantPeriodCapacity.tenant_id == tenant_id,
            TenantPeriodCapacity.benefit_period_id == period_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def set_capacity(
        self, tenant_id: UUID, period_id: UUID, capacity: int
    ) -> TenantPeriodCapacity:
        stmt = (
            insert(TenantPeriodCapacity)
            .values(
                tenant_id=tenant_id,
                benefit_period_id=period_id,
                capacity=capacity,
            )
            .on_conflict_do_update(
                constraint="uq_tenant_period_capacities",
                set_={"capacity": capacity, "updated_at": func.now()},
            )
        )
        await self.session.execute(stmt)
        row = await self.find_capacity(tenant_id, period_id)
        if row is None:  # pragma: no cover - el upsert garantiza la fila
            raise RuntimeError("No se pudo guardar el cupo del periodo")
        return row

    async def delete_capacity(self, tenant_id: UUID, period_id: UUID) -> bool:
        row = await self.find_capacity(tenant_id, period_id)
        if row is None:
            return False
        await self.session.delete(row)
        return True

    async def find_assignment(
        self, student_id: UUID, period_id: UUID, *, tenant_id: UUID | None = None
    ) -> StudentAssignment | None:
        stmt = select(StudentAssignment).where(
            StudentAssignment.student_id == student_id,
            StudentAssignment.benefit_period_id == period_id,
        )
        if tenant_id is not None:
            stmt = stmt.where(StudentAssignment.tenant_id == tenant_id)
        return await self.session.scalar(stmt)

    async def find_assignments(
        self, student_ids: Sequence[UUID], period_id: UUID
    ) -> list[StudentAssignment]:
        if not student_ids:
            return []
        stmt = select(StudentAssignment).where(
            StudentAssignment.student_id.in_(student_ids),
            StudentAssignment.benefit_period_id == period_id,
        )
        return list(await self.session.scalars(stmt))

    async def list_waitlist(self, tenant_id: UUID, period_id: UUID) -> list[StudentAssignment]:
        stmt = (
            select(StudentAssignment)
            .where(
                StudentAssignment.tenant_id == tenant_id,
                StudentAssignment.benefit_period_id == period_id,
                StudentAssignment.status == "WAITLIST",
            )
            .order_by(StudentAssignment.created_at, StudentAssignment.id)
        )
        return list(await self.session.scalars(stmt))

    async def count_assigned(self, tenant_id: UUID, period_id: UUID) -> int:
        return await self._count(period_id, status="ASSIGNED", tenant_id=tenant_id)

    async def count_waitlist(self, tenant_id: UUID, period_id: UUID) -> int:
        return await self._count(period_id, status="WAITLIST", tenant_id=tenant_id)

    async def count_global_assigned(self, period_id: UUID) -> int:
        return await self._count(period_id, status="ASSIGNED")

    async def count_global_waitlist(self, period_id: UUID) -> int:
        return await self._count(period_id, status="WAITLIST")

    async def _count(self, period_id: UUID, *, status: str, tenant_id: UUID | None = None) -> int:
        stmt = (
            select(func.count())
            .select_from(StudentAssignment)
            .where(
                StudentAssignment.benefit_period_id == period_id,
                StudentAssignment.status == status,
            )
        )
        if tenant_id is not None:
            stmt = stmt.where(StudentAssignment.tenant_id == tenant_id)
        return await self.session.scalar(stmt) or 0

    async def save(self, assignment: StudentAssignment) -> StudentAssignment:
        self.session.add(assignment)
        await self.session.flush()
        return assignment
