import logging

from app.modules.biometrics.engine import load_engine

logger = logging.getLogger(__name__)


async def preload_models() -> None:
    """Load the facial models at startup so requests never pay the cold-start cost."""
    await load_engine()
    logger.info("Facial models ready")
