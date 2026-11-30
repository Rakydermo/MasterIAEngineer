import os

import pytest
import structlog

os.environ["ANTHROPIC_API_KEY"] = "test"
os.environ["LLM_MODEL"] = "anthropic/claude-haiku-4-5"
os.environ["APP_ENV"] = "development"
os.environ["LOG_LEVEL"] = "INFO"


@pytest.fixture(autouse=True)
def disable_logger_caching(monkeypatch):
    """Keep structlog proxies uncached so ``capture_logs`` can intercept them.

    The app enables ``cache_logger_on_first_use`` at startup; once a module-level
    logger is bound, ``capture_logs`` can no longer replace its processors.
    """
    from app import main

    monkeypatch.setattr(
        main,
        "configure_logging",
        lambda: structlog.configure(cache_logger_on_first_use=False),
    )


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Evita que la caché de Settings filtre el entorno entre tests."""
    from app.config import get_settings
    from app.services.llm_service import reset_llm_state

    get_settings.cache_clear()
    reset_llm_state()
    yield
    get_settings.cache_clear()
    reset_llm_state()
