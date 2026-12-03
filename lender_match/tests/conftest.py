"""Make the service modules (schemas, main) importable from tests/, and give tests one running service."""
import sys
from pathlib import Path

import lightgbm  # noqa: F401  must load before torch: on macOS, torch first segfaults when LightGBM loads
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(scope="session")
def client():
    """The FastAPI app with its real models loaded (the lifespan runs on enter). No server or port needed."""
    from fastapi.testclient import TestClient
    import main
    with TestClient(main.app) as c:
        yield c
