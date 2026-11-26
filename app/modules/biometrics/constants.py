from typing import Final

EMBEDDING_DIM: Final = 128
MODEL_VERSION: Final = "sface-2021dec-v1"

YUNET_FILENAME: Final = "face_detection_yunet_2026may.onnx"
SFACE_FILENAME: Final = "face_recognition_sface_2021dec.onnx"
MINIFAS_FILENAME: Final = "best_model_quantized.onnx"
MODEL_FILENAMES: Final = (YUNET_FILENAME, SFACE_FILENAME, MINIFAS_FILENAME)

LIVENESS_INPUT_SIZE: Final = 128
FACE_CROP_EXPANSION: Final = 1.5

DETECTOR_INITIAL_SIZE: Final = (320, 320)
DETECTOR_SCORE_THRESHOLD: Final = 0.9
DETECTOR_NMS_THRESHOLD: Final = 0.3
DETECTOR_TOP_K: Final = 5000
