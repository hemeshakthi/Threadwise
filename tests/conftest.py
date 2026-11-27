import pytest
import tempfile
import shutil
from pathlib import Path
from src.backend.config import settings
from src.backend.database import init_db

@pytest.fixture(autouse=True)
def setup_test_db(tmp_path, monkeypatch):
    """Sets up an isolated temporary database for each test run."""
    test_db_path = tmp_path / "test_project_memory.db"
    test_data_dir = tmp_path / "storage"
    test_data_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "DATABASE_PATH", test_db_path)
    monkeypatch.setattr(settings, "DATA_DIR", test_data_dir)

    settings.init_storage()
    init_db()

    yield

    if test_data_dir.exists():
        shutil.rmtree(test_data_dir, ignore_errors=True)
