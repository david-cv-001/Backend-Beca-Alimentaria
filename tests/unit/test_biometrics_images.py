from io import BytesIO
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.modules.biometrics import images
from app.modules.biometrics.errors import InvalidImageException


def _png_bytes() -> bytes:
    ok, buffer = cv2.imencode(".png", np.zeros((8, 8, 3), dtype=np.uint8))
    assert ok
    return buffer.tobytes()


def test_decode_image_returns_bgr_array() -> None:
    result = images.decode_image(_png_bytes())
    assert result.shape == (8, 8, 3)


def test_decode_image_rejects_empty_and_garbage() -> None:
    with pytest.raises(InvalidImageException):
        images.decode_image(b"")
    with pytest.raises(InvalidImageException):
        images.decode_image(b"not an image")


def test_decode_image_rejects_oversized_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images, "settings", SimpleNamespace(face_image_max_bytes=4))
    with pytest.raises(InvalidImageException):
        images.decode_image(_png_bytes())


async def test_decode_upload_accepts_allowed_content_type() -> None:
    upload = UploadFile(
        filename="face.png",
        file=BytesIO(_png_bytes()),
        headers=Headers({"content-type": "image/png"}),
    )
    result = await images.decode_upload(upload)
    assert result.shape == (8, 8, 3)


async def test_decode_upload_rejects_unsupported_content_type() -> None:
    upload = UploadFile(
        filename="face.gif",
        file=BytesIO(_png_bytes()),
        headers=Headers({"content-type": "image/gif"}),
    )
    with pytest.raises(InvalidImageException):
        await images.decode_upload(upload)
