from typing import Final

import cv2
import numpy as np
from fastapi import UploadFile

from app.core.config import settings
from app.modules.biometrics.errors import InvalidImageException

ALLOWED_CONTENT_TYPES: Final = frozenset({"image/jpeg", "image/png", "image/webp"})


def decode_image(data: bytes) -> np.ndarray:
    """Decode image bytes in memory. Original images are never written to disk or DB."""
    if not data:
        raise InvalidImageException("La imagen está vacía")
    if len(data) > settings.face_image_max_bytes:
        raise InvalidImageException("La imagen es demasiado grande")

    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise InvalidImageException("El formato de la imagen no es válido")
    return image


async def decode_upload(upload: UploadFile) -> np.ndarray:
    """Read one bounded upload and decode it to a BGR OpenCV image."""
    if upload.content_type not in ALLOWED_CONTENT_TYPES:
        raise InvalidImageException("Formato de imagen no permitido")
    try:
        data = await upload.read(settings.face_image_max_bytes + 1)
    finally:
        await upload.close()
    return decode_image(data)
