from pathlib import Path

import pytest

from invoice_agent.erp import ErpClient
from invoice_agent.extract import known_sample
from invoice_agent.models import Invoice
from invoice_agent.store import Store

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


@pytest.fixture
def store():
    return Store(":memory:")


@pytest.fixture(scope="session")
def erp():
    return ErpClient()


@pytest.fixture
def pdf():
    """Bytes of a bundled sample: pdf('05_acme_math_error') or pdf('try_01_summit_clean')."""
    def load(name: str) -> bytes:
        folder = "try" if name.startswith("try_") else "pdf"
        return (SAMPLES / folder / f"{name}.pdf").read_bytes()
    return load


@pytest.fixture
def invoice(pdf):
    """Parsed Invoice for a bundled sample, using its ground-truth fixture."""
    return lambda name: Invoice.from_extracted(known_sample(pdf(name)))
