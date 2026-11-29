from datetime import date
from uuid import UUID

from pydantic import Field

from app.modules.benefits.models import StudentAssignment
from app.shared.schemas import CamelModel


class AssignStudentRequest(CamelModel):
    student_id: UUID


class PromoteRequest(CamelModel):
    """Opcional: promover un candidato concreto en vez del primero de la espera."""

    student_id: UUID | None = None


class AssignmentResponse(CamelModel):
    id: UUID
    student_id: UUID
    tenant_id: UUID
    tenant_name: str
    benefit_period_id: UUID
    status: str
    absence_count: int
    revoked_reason: str | None

    @classmethod
    def from_assignment(cls, assignment: StudentAssignment) -> "AssignmentResponse":
        return cls(
            id=assignment.id,
            student_id=assignment.student_id,
            tenant_id=assignment.tenant_id,
            tenant_name=assignment.tenant.name,
            benefit_period_id=assignment.benefit_period_id,
            status=assignment.status,
            absence_count=assignment.absence_count,
            revoked_reason=assignment.revoked_reason,
        )


class BenefitPeriodResponse(CamelModel):
    id: UUID
    code: str
    start_date: date
    end_date: date
    total_slots: int
    absence_limit: int
    active: bool
    assigned_count: int = 0
    available_slots: int = 0
    waitlist_count: int = 0


class SetCapacityRequest(CamelModel):
    capacity: int = Field(ge=0)


class UpdatePeriodSlotsRequest(CamelModel):
    total_slots: int = Field(ge=0)


class BatchStudentsRequest(CamelModel):
    student_ids: list[UUID] = Field(min_length=1, max_length=1000)


class BatchAssignRequest(BatchStudentsRequest):
    overflow_to_waitlist: bool = False


class BatchConflict(CamelModel):
    student_id: UUID
    reason: str


class BatchAssignmentResult(CamelModel):
    assigned: int
    waitlisted: int
    conflicts: list[BatchConflict]


class BatchWaitlistResult(CamelModel):
    waitlisted: int
    conflicts: list[BatchConflict]


class CapacityResponse(CamelModel):
    tenant_id: UUID
    period_id: UUID | None
    period_code: str | None
    capacity: int
    assigned_count: int
    available_slots: int
    waitlist_count: int
    is_override: bool
    global_total_slots: int
    global_assigned_count: int
    global_available_slots: int
