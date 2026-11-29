import pytest

from app.modules.students.constants import normalize_rfid


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0003781802", "3781802"),
        ("3781802", "3781802"),
        ("00003781802", "3781802"),
        (" 0003781802 ", "3781802"),
        ("0000", "0"),
        ("0", "0"),
        (" ab12cd ", "AB12CD"),
        ("000ABC", "000ABC"),
    ],
)
def test_normalize_rfid_strips_leading_zeros_only_for_numeric_credentials(
    raw: str, expected: str
) -> None:
    assert normalize_rfid(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "A" * 65])
def test_normalize_rfid_rejects_empty_or_too_long_credentials(raw: str) -> None:
    with pytest.raises(ValueError, match="credencial RFID"):
        normalize_rfid(raw)
