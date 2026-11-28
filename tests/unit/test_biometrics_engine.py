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


class FakeRecognizer:
    def __init__(self, feature: list[float]) -> None:
        self.feature_value = feature
        self.align_calls = 0
        self.feature_calls = 0

    def alignCrop(self, frame: np.ndarray, face: np.ndarray) -> np.ndarray:
        self.align_calls += 1
        return np.zeros((112, 112, 3), dtype=np.uint8)

    def feature(self, aligned: np.ndarray) -> np.ndarray:
        self.feature_calls += 1
        return np.asarray(self.feature_value, dtype=np.float32)


class FakeLivenessSession:
    def __init__(self, logits: list[float]) -> None:
        self.logits = logits

    def run(self, names: object, feeds: object) -> list[np.ndarray]:
        return [np.asarray(self.logits, dtype=np.float32)]


def test_analyze_detects_once_and_returns_embedding_and_liveness() -> None:
    engine = FacialEngine("unused")
    engine._loaded = True
    engine._detector = FakeDetector(np.array([[1, 1, 10, 10]], dtype=np.float32))
    recognizer = FakeRecognizer([3.0, 4.0])
    engine._recognizer = recognizer
    engine._liveness_session = FakeLivenessSession([2.0, 0.5])
    engine._liveness_input_name = "input"
    frame = np.zeros((40, 30, 3), dtype=np.uint8)

    analysis = engine.analyze(frame)

    assert analysis.embedding == pytest.approx([0.6, 0.8])
    assert analysis.liveness_score == pytest.approx(1.5)
    assert recognizer.align_calls == 1
    assert recognizer.feature_calls == 1


def test_analyze_propagates_missing_face() -> None:
    engine = FacialEngine("unused")
    engine._loaded = True
    engine._detector = FakeDetector(None)

    with pytest.raises(FaceNotDetectedException):
        engine.analyze(np.zeros((40, 30, 3), dtype=np.uint8))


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
