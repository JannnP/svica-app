import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def app(tmp_path):
    from core.web import create_app

    app = create_app(str(tmp_path / "test.db"))
    app.config["TESTING"] = True
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def conn(tmp_path):
    from core.db import connect, init_core

    c = connect(tmp_path / "unit.db")
    init_core(c)
    yield c
    c.close()
