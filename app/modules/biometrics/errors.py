from app.core.errors import AppException


class InvalidImageException(AppException):
    status_code = 400
    default_message = "La imagen no es válida"


class FaceNotDetectedException(AppException):
    status_code = 400
    default_message = "No se detectó exactamente un rostro"


class FacialEngineException(AppException):
    status_code = 503
    default_message = "El motor facial no está disponible"
