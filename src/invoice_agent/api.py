"""REST API: submit invoices, work the approval queue, read the audit log."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .erp import ErpClient, create_erp_app
from .extract import ExtractionError
from .llm import llm_available
from .models import ProcessingResult
from .pipeline import process_document
from .store import Store

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples"


class TextInvoice(BaseModel):
    text: str
    filename: str = "pasted.txt"


class ReviewAction(BaseModel):
    action: Literal["approve", "reject"]
    reviewer: str
    note: str = ""


def create_app(store: Store | None = None, erp: ErpClient | None = None) -> FastAPI:
    app = FastAPI(title="Invoice Processing Agent", version="0.1.0")
    app.state.store = store or Store()
    app.state.erp = erp or ErpClient()
    app.mount("/erp", create_erp_app())  # the mock ERP, browsable at /erp/docs

    def _process(data: bytes, filename: str) -> ProcessingResult:
        try:
            return process_document(data, filename, app.state.store, app.state.erp)
        except ExtractionError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/", response_class=HTMLResponse)
    def ui() -> str:
        return (Path(__file__).parent / "static" / "index.html").read_text()

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mode": "llm" if llm_available() else "rules"}

    @app.get("/samples")
    def samples() -> list[dict]:
        return [{"name": f.name, "text": f.read_text()} for f in sorted(SAMPLES_DIR.glob("*.txt"))]

    @app.post("/invoices", response_model=ProcessingResult)
    async def upload(file: UploadFile = File(...)) -> ProcessingResult:
        data = await file.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "File too large (5 MB max)")
        return _process(data, file.filename or "upload.txt")

    @app.post("/invoices/text", response_model=ProcessingResult)
    def submit_text(body: TextInvoice) -> ProcessingResult:
        return _process(body.text.encode(), body.filename)

    @app.get("/invoices", response_model=list[ProcessingResult])
    def list_invoices() -> list[ProcessingResult]:
        return app.state.store.list()

    @app.get("/invoices/{invoice_id}", response_model=ProcessingResult)
    def get_invoice(invoice_id: int) -> ProcessingResult:
        result = app.state.store.get(invoice_id)
        if not result:
            raise HTTPException(404, "Invoice not found")
        return result

    @app.get("/approvals", response_model=list[ProcessingResult])
    def approval_queue() -> list[ProcessingResult]:
        return app.state.store.list("pending")

    @app.post("/approvals/{invoice_id}", response_model=ProcessingResult)
    def review(invoice_id: int, body: ReviewAction) -> ProcessingResult:
        try:
            return app.state.store.review(invoice_id, body.action, body.reviewer, body.note)
        except KeyError:
            raise HTTPException(404, "Invoice not found") from None
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @app.get("/audit")
    def audit(invoice_id: int | None = None) -> list[dict]:
        return app.state.store.audit(invoice_id)

    return app


app = create_app()
