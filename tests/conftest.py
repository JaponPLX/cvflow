import os
import tempfile
import pytest

test_dir = tempfile.mkdtemp()
test_db = f"sqlite:///{test_dir}/test.db"
os.environ["DATABASE_URL"] = test_db
os.environ["UPLOAD_DIR"] = os.path.join(test_dir, "storage")

from app.config import settings
settings.database_url = test_db
settings.upload_dir = os.path.join(test_dir, "storage")

from app.database import engine, Base
from app.main import migrate_schema


@pytest.fixture(autouse=True, scope="session")
def setup_test_db():
    Base.metadata.create_all(engine)
    migrate_schema()
