from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.modules.students.models import Student
from app.shared.schemas import CamelModel

STUDENT_NUMBER_PATTERN = r"^[a-zA-Z0-9-]{3,30}$"
FULL_NAME_PATTERN = r"^[\p{L}\s.'-]{3,120}$"


class StudentWriteRequest(CamelModel):
    """Campos editables de un becario (alta y actualización comparten contrato)."""

    student_number: str = Field(min_length=3, max_length=30, pattern=STUDENT_NUMBER_PATTERN)
    full_name: str = Field(min_length=3, max_length=120, pattern=FULL_NAME_PATTERN)
    tenant_id: UUID | None = None
    active: bool = True

    @field_validator("student_number", "full_name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class CreateStudentRequest(StudentWriteRequest):
    pass


class UpdateStudentRequest(StudentWriteRequest):
    pass


class StudentStatusRequest(CamelModel):
    active: bool


class StudentResponse(CamelModel):
    id: UUID
    student_number: str
    full_name: str
    tenant_id: UUID
    tenant_name: str
    active: bool
    created_at: datetime

    @classmethod
    def from_student(cls, student: Student) -> "StudentResponse":
        return cls(
            id=student.id,
            student_number=student.student_number,
            full_name=student.full_name,
            tenant_id=student.tenant_id,
            tenant_name=student.tenant.name,
            active=student.active,
            created_at=student.created_at,
        )
