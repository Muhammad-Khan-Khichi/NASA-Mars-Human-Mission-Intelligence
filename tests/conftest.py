"""Shared pytest fixtures."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    """Create an isolated FastAPI test client."""
    get_settings.cache_clear()
    application = create_app()
    with TestClient(application) as test_client:
        yield test_client
