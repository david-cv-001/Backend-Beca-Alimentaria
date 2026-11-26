from pathlib import Path

import numpy as np
import pytest

from app.modules.biometrics import engine as engine_module
from app.modules.biometrics.engine import (
    FacialEngine,
    crop_square,
    preprocess_liveness,
)
from app.modules.biometrics.errors import FaceNotDetectedException, FacialEngineException


class FakeDetector:
    def __init__(self, faces: object) -> None:
        self.faces = faces
        self.input_size: tuple[int, int] | None = None

    def setInputSize(self, size: tuple[int, int]) -> None:
        self.input_size = size

    def detect(self, frame: np.ndarray) -> tuple[int, object]:
        return 1, self.faces


def test_similarity_is_cosine_for_unit_vectors() -> None:
    assert FacialEngine.similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert FacialEngine.similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert FacialEngine.similarity([2.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)


def test_similarity_rejects_mismatched_or_zero_embeddings() -> None:
    with pytest.raises(ValueError):
        FacialEngine.similarity([1.0, 0.0], [1.0, 0.0, 0.0])
    with pytest.raises(ValueError):
        FacialEngine.similarity([0.0, 0.0], [1.0, 0.0])


def test_preprocess_liveness_matches_upstream_contract() -> None:
    crop = np.full((64, 32, 3), 128, dtype=np.uint8)
    result = preprocess_liveness(crop)
    assert result.shape == (3, 128, 128)
    assert result.dtype == np.float32
    assert float(result.min()) >= 0.0
    assert float(result.max()) <= 1.0


def test_crop_square_pads_out_of_frame_faces() -> None:
    image = np.zeros((20, 20, 3), dtype=np.uint8)
    result = crop_square(image, (-4, -4, 10, 10))
    assert result.shape == (15, 15, 3)


def test_load_fails_fast_when_models_are_missing(tmp_path: Path) -> None:
    engine = FacialEngine(tmp_path)
    with pytest.raises(RuntimeError, match="best_model_quantized.onnx"):
        engine.load()
    assert not engine.is_loaded


def test_detect_single_face_requires_exactly_one_face() -> None:
    frame = np.zeros((40, 30, 3), dtype=np.uint8)
    engine = FacialEngine("unused")
    engine._loaded = True

    engine._detector = FakeDetector(None)
    with pytest.raises(FaceNotDetectedException):
        engine.detect_single_face(frame)

    engine._detector = FakeDetector(np.zeros((2, 15), dtype=np.float32))
    with pytest.raises(FaceNotDetectedException):
        engine.detect_single_face(frame)

    engine._detector = FakeDetector(np.array([[1, 1, 10, 10]], dtype=np.float32))
    face = engine.detect_single_face(frame)
    assert face.shape == (4,)
    assert engine._detector.input_size == (30, 40)


def test_get_engine_requires_a_loaded_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_module, "_engine", None)
    with pytest.raises(FacialEngineException):
        engine_module.get_engine()
