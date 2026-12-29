import pytest

from scripts.seed_database import seed
from src.database import make_session_factory


@pytest.fixture
def factory(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path}/test.db")
    seed(sessions)
    return sessions
