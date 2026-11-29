from typing import Final

ASSIGNMENT_STATUSES: Final = ("ASSIGNED", "WAITLIST", "RELEASED", "REVOKED")

# ``UNASSIGNED`` es un filtro de listado, no un estado persistado en la BD.
STUDENT_FILTER_STATUSES: Final = ASSIGNMENT_STATUSES + ("UNASSIGNED",)

DEFAULT_ABSENCE_LIMIT: Final = 6
DEFAULT_TIMEZONE: Final = "America/Mexico_City"
SIX_ABSENCES_REASON: Final = "SIX_ABSENCES"
