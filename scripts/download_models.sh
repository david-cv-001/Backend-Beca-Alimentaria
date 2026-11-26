#!/usr/bin/env bash
# Download the ONNX models used by the facial engine and verify their SHA-256.
# Usages: ./scripts/download_models.sh [target_directory]
set -euo pipefail

MODELS_DIR="${1:-/app/models}"
mkdir -p "$MODELS_DIR"

YUNET_URL="https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2026may.onnx"
YUNET_SHA="ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0"
SFACE_URL="https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
SFACE_SHA="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
MINIFAS_URL="https://raw.githubusercontent.com/facenox/face-antispoof-onnx/main/models/best_model_quantized.onnx"
MINIFAS_SHA="fde20585635cae62ed1d41796f76b6f8bc4b92cd91ec1cf0f1bc6485d2d587a9"

download() {
    local url="$1" destination="$2" expected="$3"
    if [[ ! -f "$destination" ]]; then
        echo "Downloading $destination"
        curl -fL --retry 3 --progress-bar "$url" -o "$destination"
    fi
    local actual
    actual="$(sha256sum "$destination" | awk '{print $1}')"
    if [[ "$actual" != "$expected" ]]; then
        echo "Checksum mismatch for $destination" >&2
        echo "  expected: $expected" >&2
        echo "  actual:   $actual" >&2
        exit 1
    fi
    echo "OK: $destination"
}

download "$YUNET_URL" "$MODELS_DIR/face_detection_yunet_2026may.onnx" "$YUNET_SHA"
download "$SFACE_URL" "$MODELS_DIR/face_recognition_sface_2021dec.onnx" "$SFACE_SHA"
download "$MINIFAS_URL" "$MODELS_DIR/best_model_quantized.onnx" "$MINIFAS_SHA"
