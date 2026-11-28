from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np
import onnxruntime as ort

from app.core.config import settings
from app.modules.biometrics.constants import (
    DETECTOR_INITIAL_SIZE,
    DETECTOR_NMS_THRESHOLD,
    DETECTOR_SCORE_THRESHOLD,
    DETECTOR_TOP_K,
    FACE_CROP_EXPANSION,
    LIVENESS_INPUT_SIZE,
    MINIFAS_FILENAME,
    MODEL_FILENAMES,
    SFACE_FILENAME,
    YUNET_FILENAME,
)
from app.modules.biometrics.errors import FaceNotDetectedException, FacialEngineException

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FaceAnalysis:
    """Resultado de analizar un frame: embedding SFace y score de MiniFASNet."""

    embedding: list[float]
    liveness_score: float


_engine: FacialEngine | None = None


def crop_square(image: np.ndarray, bbox: np.ndarray | Sequence[float]) -> np.ndarray:
    """Crop a square around a YuNet bbox, padding out-of-frame edges by reflection."""
    x, y, width, height = (float(value) for value in bbox[:4])
    if width <= 0 or height <= 0:
        raise FaceNotDetectedException()

    center_x, center_y = x + width / 2, y + height / 2
    size = int(max(width, height) * FACE_CROP_EXPANSION)
    x1, y1 = int(center_x - size / 2), int(center_y - size / 2)
    x2, y2 = x1 + size, y1 + size
    image_height, image_width = image.shape[:2]

    crop = image[max(0, y1) : min(image_height, y2), max(0, x1) : min(image_width, x2)]
    if crop.size == 0:
        raise FaceNotDetectedException()
    return cv2.copyMakeBorder(
        crop,
        max(0, -y1),
        max(0, y2 - image_height),
        max(0, -x1),
        max(0, x2 - image_width),
        cv2.BORDER_REFLECT_101,
    )


def preprocess_liveness(crop: np.ndarray) -> np.ndarray:
    """Letterbox an RGB crop to 128x128, normalize to [0,1] and return CHW float32.

    Matches the upstream MiniFAS preprocessing (facenox/face-antispoof-onnx).
    """
    height, width = crop.shape[:2]
    ratio = LIVENESS_INPUT_SIZE / max(height, width)
    scaled_width, scaled_height = int(width * ratio), int(height * ratio)
    interpolation = cv2.INTER_LANCZOS4 if ratio > 1.0 else cv2.INTER_AREA
    resized = cv2.resize(crop, (scaled_width, scaled_height), interpolation=interpolation)

    delta_width = LIVENESS_INPUT_SIZE - scaled_width
    delta_height = LIVENESS_INPUT_SIZE - scaled_height
    top, bottom = delta_height // 2, delta_height - delta_height // 2
    left, right = delta_width // 2, delta_width - delta_width // 2
    padded = cv2.copyMakeBorder(resized, top, bottom, left, right, cv2.BORDER_REFLECT_101)
    return padded.transpose(2, 0, 1).astype(np.float32) / 255.0


class FacialEngine:
    """YuNet detector + SFace recognizer + MiniFASNet liveness.

    One instance is shared by the process. OpenCV's detector keeps mutable input
    size, so all calls are serialized with a lock when running in the threadpool.
    """

    def __init__(self, models_dir: str | Path) -> None:
        self.models_dir = Path(models_dir)
        self._lock = threading.RLock()
        self._detector: Any = None
        self._recognizer: Any = None
        self._liveness_session: ort.InferenceSession | None = None
        self._liveness_input_name: str | None = None
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        """Load all three models and validate the MiniFASNet input/output contract."""
        missing = [name for name in MODEL_FILENAMES if not (self.models_dir / name).is_file()]
        if missing:
            raise RuntimeError(
                f"Missing facial model files in {self.models_dir}: {', '.join(missing)}"
            )

        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        session = ort.InferenceSession(
            str(self.models_dir / MINIFAS_FILENAME),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

        inputs = session.get_inputs()
        outputs = session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise RuntimeError("MiniFASNet must have exactly one input and one output")
        input_shape = inputs[0].shape
        output_shape = outputs[0].shape
        expected_input = [None, 3, LIVENESS_INPUT_SIZE, LIVENESS_INPUT_SIZE]
        if len(input_shape) != 4 or list(input_shape[1:]) != expected_input[1:]:
            raise RuntimeError(f"Unexpected MiniFASNet input shape: {input_shape}")
        if len(output_shape) != 2 or output_shape[1] != 2:
            raise RuntimeError(f"Unexpected MiniFASNet output shape: {output_shape}")

        detector = cv2.FaceDetectorYN.create(
            str(self.models_dir / YUNET_FILENAME),
            "",
            DETECTOR_INITIAL_SIZE,
            DETECTOR_SCORE_THRESHOLD,
            DETECTOR_NMS_THRESHOLD,
            DETECTOR_TOP_K,
        )
        recognizer = cv2.FaceRecognizerSF.create(str(self.models_dir / SFACE_FILENAME), "")

        self._detector = detector
        self._recognizer = recognizer
        self._liveness_session = session
        self._liveness_input_name = inputs[0].name
        self._loaded = True
        logger.info(
            "Facial engine loaded models_dir=%s count=%d", self.models_dir, len(MODEL_FILENAMES)
        )

    def detect_single_face(self, frame: np.ndarray) -> np.ndarray:
        """Return the only detected face; zero or several faces are an error."""
        self._ensure_loaded()
        height, width = frame.shape[:2]
        with self._lock:
            self._detector.setInputSize((width, height))
            _, faces = self._detector.detect(frame)
        if faces is None or len(faces) != 1:
            raise FaceNotDetectedException()
        face = np.asarray(faces[0])
        if face[2] <= 0 or face[3] <= 0:
            raise FaceNotDetectedException()
        return face

    def embedding(self, frame: np.ndarray) -> list[float]:
        """Align the detected face and return a unit-length SFace embedding."""
        self._ensure_loaded()
        face = self.detect_single_face(frame)
        with self._lock:
            aligned = self._recognizer.alignCrop(frame, face)
            feature = np.asarray(self._recognizer.feature(aligned)).flatten()
        norm = float(np.linalg.norm(feature))
        if not np.isfinite(norm) or norm == 0.0:
            raise FacialEngineException("Empty face embedding")
        return cast(list[float], (feature / norm).tolist())

    def liveness_score(self, frame: np.ndarray, face: np.ndarray) -> float:
        """Return `real_logit - spoof_logit` for the face crop (higher means real)."""
        self._ensure_loaded()
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        batch = preprocess_liveness(crop_square(rgb, face))[None, ...]
        with self._lock:
            session = self._liveness_session
            input_name = self._liveness_input_name
            if session is None or input_name is None:
                raise FacialEngineException()
            logits = np.asarray(session.run([], {input_name: batch})[0]).flatten()
        if logits.shape != (2,):
            raise FacialEngineException("Unexpected MiniFASNet logits")
        return float(logits[0]) - float(logits[1])

    def analyze(self, frame: np.ndarray) -> FaceAnalysis:
        """Detect once and return embedding + liveness for the same face."""
        face = self.detect_single_face(frame)
        with self._lock:
            aligned = self._recognizer.alignCrop(frame, face)
            feature = np.asarray(self._recognizer.feature(aligned)).flatten()
        norm = float(np.linalg.norm(feature))
        if not np.isfinite(norm) or norm == 0.0:
            raise FacialEngineException("Empty face embedding")
        embedding = cast(list[float], (feature / norm).tolist())
        return FaceAnalysis(embedding=embedding, liveness_score=self.liveness_score(frame, face))

    @staticmethod
    def similarity(reference: Sequence[float], candidate: Sequence[float]) -> float:
        """Cosine similarity of two embeddings."""
        left = np.asarray(reference, dtype=np.float32)
        right = np.asarray(candidate, dtype=np.float32)
        if left.shape != right.shape:
            raise ValueError("Embeddings must have the same dimension")
        norm = float(np.linalg.norm(left) * np.linalg.norm(right))
        if norm == 0.0:
            raise ValueError("Embedding norm is zero")
        return float(np.dot(left, right) / norm)

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            raise FacialEngineException()


async def load_engine() -> None:
    """Build the shared engine in a worker thread during application startup."""
    global _engine

    def _create() -> FacialEngine:
        engine = FacialEngine(settings.models_dir)
        engine.load()
        return engine

    _engine = await asyncio.to_thread(_create)


def get_engine() -> FacialEngine:
    """Return the loaded engine; endpoints may call it from a threadpool."""
    if _engine is None or not _engine.is_loaded:
        raise FacialEngineException()
    return _engine


def set_engine(engine: FacialEngine | None) -> None:
    """Replace the shared engine (used by tests to inject a deterministic fake)."""
    global _engine
    _engine = engine
