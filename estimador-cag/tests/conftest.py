import os

import pytest
import structlog

os.environ["ANTHROPIC_API_KEY"] = "test"
os.environ["LLM_MODEL"] = "anthropic/claude-haiku-4-5"
os.environ["APP_ENV"] = "development"
os.environ["LOG_LEVEL"] = "INFO"
# Keep tests hermetic: the developer's .env may enable/alter these.
os.environ["GUARDRAILS_MODE"] = "log_only"
os.environ["CACHE_ENABLED"] = "false"
os.environ["CACHE_BACKEND"] = "redis"
os.environ["CACHE_TTL_S"] = "86400"
os.environ["CACHE_TIMEOUT_MS"] = "100"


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
def fake_cache_embedding(monkeypatch):
    """Keep semantic-cache tests hermetic: no Voyage call from the cache layer."""
    from app.services import cache as cache_module
    from tests.helpers import fake_embed

    monkeypatch.setattr(cache_module, "embed_description", fake_embed)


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
