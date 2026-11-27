from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.modules.benefits.constants import DEFAULT_ABSENCE_LIMIT
from app.modules.students.constants import PROGRAM_CODES, mask_rfid
from app.modules.students.models import Student
from app.shared.schemas import CamelModel

STUDENT_NUMBER_PATTERN = r"^[a-zA-Z0-9-]{3,30}$"
FULL_NAME_PATTERN = r"^[\p{L}\s.'-]{3,120}$"


class StudentWriteRequest(CamelModel):
    """Campos editables de un becario (alta y actualización comparten contrato)."""

    student_number: str = Field(min_length=3, max_length=30, pattern=STUDENT_NUMBER_PATTERN)
    full_name: str = Field(min_length=3, max_length=120, pattern=FULL_NAME_PATTERN)
    tenant_id: UUID | None = None
    program_code: str | None = Field(default=None, max_length=10)
    active: bool = True

    @field_validator("student_number", "full_name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("program_code", mode="before")
    @classmethod
    def _normalize_program_code(cls, value: object) -> object:
        if value is None or value == "":
            return None
        if not isinstance(value, str):
            return value
        code = value.strip().upper()
        if code not in PROGRAM_CODES:
            raise ValueError("El código de licenciatura no es válido")
        return code


class CreateStudentRequest(StudentWriteRequest):
    pass


class UpdateStudentRequest(StudentWriteRequest):
    pass


class StudentStatusRequest(CamelModel):
    active: bool


class CredentialRequest(CamelModel):
    rfid: str = Field(min_length=1, max_length=64)


class CredentialResponse(CamelModel):
    rfid_masked: str | None


class AssignmentSummary(CamelModel):
    tenant_id: UUID
    tenant_name: str
    status: str
    absence_count: int
    absence_limit: int
    revoked_reason: str | None


class StudentResponse(CamelModel):
    id: UUID
    student_number: str
    full_name: str
    tenant_id: UUID
    tenant_name: str
    program_code: str | None
    rfid_masked: str | None
    assignment: AssignmentSummary | None
    active: bool
    created_at: datetime

    @classmethod
    def from_student(
        cls,
        student: Student,
        *,
        assignment: AssignmentSummary | None = None,
        absence_limit: int = DEFAULT_ABSENCE_LIMIT,
    ) -> "StudentResponse":
        return cls(
            id=student.id,
            student_number=student.student_number,
            full_name=student.full_name,
            tenant_id=student.tenant_id,
            tenant_name=student.tenant.name,
            program_code=student.program_code,
            rfid_masked=mask_rfid(student.rfid),
            assignment=assignment,
            active=student.active,
            created_at=student.created_at,
        )
