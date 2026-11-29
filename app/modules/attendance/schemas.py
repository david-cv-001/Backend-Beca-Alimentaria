from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.modules.attendance.models import MealAttendance
from app.shared.schemas import CamelModel


class AmbiguousCandidate(CamelModel):
    student_id: UUID
    student_number: str
    full_name: str
    rfid_masked: str | None


class MealAttendanceResponse(CamelModel):
    id: UUID
    tenant_id: UUID
    student_id: UUID
    student_number: str
    student_name: str
    benefit_period_id: UUID
    assignment_id: UUID
    meal_type: str
    service_date: date
    status: str
    source: str
    checked_in_at: datetime | None
    verification_attempt_id: UUID | None
    justification_note: str | None
    justified_at: datetime | None

    @classmethod
    def from_attendance(cls, attendance: MealAttendance) -> "MealAttendanceResponse":
        return cls(
            id=attendance.id,
            tenant_id=attendance.tenant_id,
            student_id=attendance.student_id,
            student_number=attendance.student.student_number,
            student_name=attendance.student.full_name,
            benefit_period_id=attendance.benefit_period_id,
            assignment_id=attendance.assignment_id,
            meal_type=attendance.meal_type,
            service_date=attendance.service_date,
            status=attendance.status,
            source=attendance.source,
            checked_in_at=attendance.checked_in_at,
            verification_attempt_id=attendance.verification_attempt_id,
            justification_note=attendance.justification_note,
            justified_at=attendance.justified_at,
        )


class CheckInResponse(CamelModel):
    attendance: MealAttendanceResponse | None = None
    verification_result: str
    similarity: float | None
    liveness_score: float | None


class JustifyAttendanceRequest(CamelModel):
    justification_note: str = Field(min_length=1, max_length=255)


class CloseWindowsRequest(CamelModel):
    tenant_id: UUID | None = None
    service_date: date | None = None
    meal_type: str | None = Field(default=None, pattern="^(BREAKFAST|LUNCH)$")


class CloseWindowsResponse(CamelModel):
    processed_windows: int
    absences_created: int
    revoked_assignments: int
    promoted_assignments: int
