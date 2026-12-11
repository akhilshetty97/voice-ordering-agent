import pytest


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    """Importing the agent loads .env, which points at the real database. Tests must
    never write to it, so every test starts without DATABASE_URL."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
