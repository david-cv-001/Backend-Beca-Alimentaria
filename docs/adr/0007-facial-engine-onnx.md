# 0007 - ONNX Facial Engine

- Status: Accepted
- Date: 2026-11-26
- Supersedes the model, detector, metric, threshold and embedding size decisions of ADR 0005

## Context
ADR 0005 selected DeepFace/Facenet512 before the facial pipeline was validated. A separate
spike (`scripts/spike_facial.py`) demonstrated a CPU-only pipeline using OpenCV Zoo's YuNet
(detection) and SFace (recognition), plus facenox's MiniFASNet (passive liveness). Those weights
have permissive licenses, are small enough to ship in the image, and avoid pulling TensorFlow
into the API container. Embeddings are 128 floats, not 512.

The threshold in ADR 0005 (0.32) belongs to Facenet512 and must not be reused with SFace.
OpenCV documents 0.363 as a starting point for SFace cosine similarity; it still has to be
calibrated with real cameras and lighting (`scripts/calibrate_faces.py`, planned).

## Decision
- Detector: YuNet (`face_detection_yunet_2026may.onnx`)
- Recognizer: SFace (`face_recognition_sface_2021dec.onnx`), 128-dimensional embedding
- Liveness: MiniFASNet (`best_model_quantized.onnx`, facenox), averaged over 5 frames
- Metric: cosine similarity (SFace `FR_COSINE`)
- Initial match threshold: 0.363, configurable via `FACE_MATCH_THRESHOLD`
- Initial liveness logit threshold: 0.0, configurable via `LIVENESS_LOGIT_THRESHOLD`
- Models are downloaded and SHA-256 verified during the Docker build into `MODELS_DIR`;
  no network access at runtime. License texts live in `models/LICENSES/`.
- Storage: `pgvector` column `vector(128)` with a `model_version` column. 1:1 verification
  compares cosine similarity in Python against the student's stored samples; SQL-side 1:N
  search is not needed for the expected 300-500 students.
- Enrollment requires a live face in 3-5 frames; verification requires a claimed student id
  and multiple frames so liveness is not decided from a single image.
- Original images are never persisted (ADR 0006).

## Consequences
- The `deepface` and `tf-keras` extras are removed from the biometrics dependency set.
- Changing the recognition model later requires a migration (different embedding dimension)
  or a second versioned column; `model_version` makes the transition explicit.
- Thresholds are provisional until calibration with real faces; a too-low threshold admits
  the wrong person, a too-high one rejects the rightful student.
- The MiniFASNet contract was verified against the upstream `demo.py` and `src/inference`:
  128x128 RGB letterbox crop, `/255` normalization, CHW float32, logits ordered
  `[real, spoof]`. The engine validates input/output shapes at load time and uses
  `real - spoof` as the liveness score.
