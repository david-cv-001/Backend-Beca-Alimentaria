import asyncio
import logging
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)

MODEL_FILENAMES = (
    "face_detection_yunet_2026may.onnx",
    "face_recognition_sface_2021dec.onnx",
    "best_model_quantized.onnx",
)


async def preload_models() -> None:
    """Validate the model files at startup before accepting requests.

    The engine itself is loaded in a later phase; failing here avoids serving an API
    whose facial endpoints would fail on their first request.
    """

    def _load() -> None:
        models_dir = Path(settings.models_dir)
        missing = [name for name in MODEL_FILENAMES if not (models_dir / name).is_file()]
        if missing:
            raise RuntimeError(f"Missing facial model files in {models_dir}: {', '.join(missing)}")
        logger.info(
            "Facial model files verified models_dir=%s count=%d",
            models_dir,
            len(MODEL_FILENAMES),
        )

    await asyncio.to_thread(_load)
