import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging
from app.modules.attendance.router import router as attendance_router
from app.modules.auth.router import router as auth_router
from app.modules.benefits.router import router as benefits_router
from app.modules.biometrics.router import router as biometrics_router
from app.modules.students.router import router as students_router
from app.modules.tenants.router import router as tenants_router
from app.modules.users.router import router as users_router

logger = logging.getLogger(__name__)


async def _attendance_window_loop() -> None:
    from app.db.session import AsyncSessionLocal
    from app.modules.attendance.repository import AttendanceRepository
    from app.modules.attendance.service import AttendanceService
    from app.modules.benefits.repository import BenefitRepository
    from app.modules.biometrics.engine import get_engine
    from app.modules.biometrics.repository import BiometricsRepository
    from app.modules.biometrics.service import BiometricService
    from app.modules.students.repository import StudentRepository
    from app.modules.tenants.repository import TenantRepository

    while True:
        try:
            async with AsyncSessionLocal() as session:
                biometric_service = BiometricService(
                    BiometricsRepository(session), StudentRepository(session), get_engine()
                )
                service = AttendanceService(
                    AttendanceRepository(session),
                    BenefitRepository(session),
                    StudentRepository(session),
                    TenantRepository(session),
                    biometric_service,
                )
                await service.close_windows()
        except Exception:
            logger.exception("Attendance window close loop failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    from app.modules.biometrics.loader import preload_models

    await preload_models()
    task = asyncio.create_task(_attendance_window_loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    openapi_url="/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

cors_origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

# Routers de los módulos. Se agregan a medida que se implementan.
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(tenants_router, prefix=settings.api_v1_prefix)
app.include_router(benefits_router, prefix=settings.api_v1_prefix)
app.include_router(biometrics_router, prefix=settings.api_v1_prefix)
app.include_router(attendance_router, prefix=settings.api_v1_prefix)
app.include_router(users_router, prefix=settings.api_v1_prefix)
app.include_router(students_router, prefix=settings.api_v1_prefix)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
