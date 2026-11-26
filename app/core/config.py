from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        # .env files created before the ONNX migration still contain old FACE_* keys.
        extra="ignore",
    )

    app_name: str = "backend-beca-alimentaria"
    environment: str = "dev"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/beca_alimentaria"
    database_echo: bool = False

    jwt_secret_key: str = "change-me-in-production-min-32-chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    cors_origins: str = "http://localhost:4200"

    # Biometrics: YuNet + SFace + MiniFASNet (see ADR 0007).
    models_dir: str = "/app/models"
    face_match_threshold: float = Field(default=0.363, ge=0.0, le=1.0)
    face_duplicate_threshold: float = Field(default=0.363, ge=0.0, le=1.0)
    liveness_logit_threshold: float = 0.0
    liveness_frames: int = Field(default=5, gt=0)
    face_image_max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)

    first_superadmin_username: str = "superadmin"
    first_superadmin_email: str = "superadmin@beca.com"
    first_superadmin_password: str = "admin123"


settings = Settings()
