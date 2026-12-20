from pathlib import Path

import pytest

from invoice_agent.erp import ErpClient
from invoice_agent.store import Store

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


@pytest.fixture
def store():
    return Store(":memory:")


@pytest.fixture(scope="session")
def erp():
    return ErpClient()


@pytest.fixture
def sample():
    return lambda name: (SAMPLES / name).read_bytes()
