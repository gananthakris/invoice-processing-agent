"""REST API and web app: invoices, approvals, settings, reporting and the audit log."""

from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from .erp import ErpClient, create_erp_app
from .extract import ExtractionError
from .llm import MODEL, llm_available
from .models import OPEN_STATUSES, AppSettings, ProcessingResult, User
from .pipeline import LLM_DAILY_LIMIT, process_document
from .seed import DEMO_PASSWORD, USERS, seed
from .store import Store, WorkflowError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
UPLOADS_PER_HOUR = int(os.environ.get("UPLOADS_PER_HOUR", "30"))
DEMO_MODE = os.environ.get("DEMO_MODE", "1") == "1"
ROOT = Path(__file__).resolve().parents[2]
TRY_DIR = ROOT / "samples" / "try"
WEB_DIR = Path(os.environ.get("WEB_DIR", Path(__file__).parent / "web"))
STATUS_FILTERS = {
    "open": OPEN_STATUSES,
    "pending_review": ("pending_review",),
    "pending_manager": ("pending_manager",),
    "approved": ("approved", "auto_approved"),
    "rejected": ("rejected",),
    "correction_requested": ("correction_requested",),
}


class Login(BaseModel):
    username: str
    password: str


class ReviewAction(BaseModel):
    action: Literal["approve", "reject", "request_correction"]
    note: str = ""


def create_app(store: Store | None = None, erp: ErpClient | None = None, demo: bool = DEMO_MODE) -> FastAPI:
    app = FastAPI(title="Northbridge AP: Invoice Processing Agent", version="1.0.0", docs_url="/api/docs",
                  openapi_url="/api/openapi.json")
    app.add_middleware(
        SessionMiddleware,
        secret_key=os.environ.get("SESSION_SECRET") or secrets.token_hex(32),
        same_site="lax",
        https_only=os.environ.get("HTTPS_ONLY", "0") == "1",
        max_age=8 * 3600,
    )
    store = store or Store()
    erp = erp or ErpClient()
    app.state.store, app.state.erp = store, erp
    if demo and not store.list():
        seed(store, erp)
    app.mount("/erp", create_erp_app())  # the mock ERP, as its own REST service

    uploads: dict[str, deque] = defaultdict(deque)

    # -- auth -------------------------------------------------------------

    def current_user(request: Request) -> User:
        username = request.session.get("user")
        user = store.user(username) if username else None
        if not user:
            raise HTTPException(401, "Sign in required")
        return user

    def manager(user: User = Depends(current_user)) -> User:
        if user.role != "manager":
            raise HTTPException(403, "Managers only")
        return user

    @app.post("/api/auth/login")
    def login(body: Login, request: Request) -> User:
        user = store.authenticate(body.username, body.password)
        if not user:
            raise HTTPException(401, "Wrong username or password")
        request.session["user"] = user.username
        return user

    @app.post("/api/auth/logout")
    def logout(request: Request) -> dict:
        request.session.clear()
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(user: User = Depends(current_user)) -> User:
        return user

    @app.get("/api/config")
    def config() -> dict:
        return {
            "company": "Northbridge Manufacturing",
            "ai_enabled": llm_available(),
            "model": MODEL if llm_available() else None,
            "ai_calls_left_today": max(LLM_DAILY_LIMIT - store.llm_calls_today(), 0) if llm_available() else 0,
            "demo": demo,
            "demo_users": [{"username": u, "name": n, "role": r} for u, n, r in USERS] if demo else [],
            "demo_password": DEMO_PASSWORD if demo else None,
        }

    # -- invoices ---------------------------------------------------------

    @app.get("/api/invoices", response_model=list[ProcessingResult])
    def list_invoices(status: str | None = None, _: User = Depends(current_user)) -> list[ProcessingResult]:
        if status and status not in STATUS_FILTERS:
            raise HTTPException(400, f"status must be one of {', '.join(STATUS_FILTERS)}")
        return store.list(STATUS_FILTERS[status] if status else None)

    @app.get("/api/invoices/{invoice_id}", response_model=ProcessingResult)
    def get_invoice(invoice_id: int, _: User = Depends(current_user)) -> ProcessingResult:
        result = store.get(invoice_id)
        if not result:
            raise HTTPException(404, "Invoice not found")
        return result

    @app.get("/api/invoices/{invoice_id}/document")
    def get_document(invoice_id: int, _: User = Depends(current_user)) -> Response:
        doc = store.document(invoice_id)
        if not doc:
            raise HTTPException(404, "No document stored for this invoice")
        safe_name = "".join(ch for ch in doc["filename"] if ch.isalnum() or ch in "._-") or "invoice"
        return Response(
            doc["content"],
            media_type=doc["media_type"],
            headers={"Content-Disposition": f'inline; filename="{safe_name}"',
                     "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/invoices/{invoice_id}/preview.png")
    def preview(invoice_id: int, page: int = 0, _: User = Depends(current_user)) -> Response:
        """First page (or ?page=n) of a PDF as an image, so the preview works in every browser."""
        doc = store.document(invoice_id)
        if not doc or doc["media_type"] != "application/pdf":
            raise HTTPException(404, "No PDF stored for this invoice")
        png = render_page(doc["content"], page)
        if png is None:
            raise HTTPException(404, "Page not found")
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/invoices/{invoice_id}/audit")
    def invoice_audit(invoice_id: int, _: User = Depends(current_user)) -> list[dict]:
        return store.audit(invoice_id)

    @app.post("/api/invoices", response_model=ProcessingResult)
    async def upload(request: Request, file: UploadFile = File(...), user: User = Depends(current_user)) -> ProcessingResult:
        ip = request.client.host if request.client else "unknown"
        window = uploads[ip]
        now = time.time()
        while window and now - window[0] > 3600:
            window.popleft()
        if len(window) >= UPLOADS_PER_HOUR:
            raise HTTPException(429, "Upload limit reached for this hour. Try again later.")
        window.append(now)

        data = await file.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "File too large (5 MB max)")
        name = Path(file.filename or "upload.pdf").name
        if not name.lower().endswith((".pdf", ".txt")):
            raise HTTPException(415, "Upload a PDF or .txt invoice")
        try:
            return process_document(data, name, store, erp)
        except ExtractionError as e:
            raise HTTPException(422, str(e)) from e

    # -- approvals --------------------------------------------------------

    @app.post("/api/approvals/{invoice_id}", response_model=ProcessingResult)
    def review(invoice_id: int, body: ReviewAction, user: User = Depends(current_user)) -> ProcessingResult:
        try:
            return store.review(invoice_id, body.action, user, body.note)
        except KeyError:
            raise HTTPException(404, "Invoice not found") from None
        except WorkflowError as e:
            raise HTTPException(409, str(e)) from e

    # -- sample invoices to try -------------------------------------------

    @app.get("/api/try-samples")
    def try_samples(_: User = Depends(current_user)) -> list[str]:
        return sorted(p.name for p in TRY_DIR.glob("*.pdf"))

    @app.get("/api/try-samples/{name}")
    def try_sample(name: str, _: User = Depends(current_user)) -> FileResponse:
        path = (TRY_DIR / Path(name).name)
        if not path.is_file():
            raise HTTPException(404, "Sample not found")
        return FileResponse(path, media_type="application/pdf", filename=path.name)

    # -- reporting, ERP data, settings, audit -----------------------------

    @app.get("/api/metrics")
    def metrics(_: User = Depends(current_user)) -> dict:
        return store.metrics()

    @app.get("/api/export/approved.csv")
    def export(_: User = Depends(current_user)) -> PlainTextResponse:
        return PlainTextResponse(
            store.export_approved_csv(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="approved_invoices.csv"'},
        )

    @app.get("/api/erp/vendors")
    def vendors(_: User = Depends(current_user)) -> list[dict]:
        return erp.vendors()

    @app.get("/api/erp/purchase-orders")
    def purchase_orders(_: User = Depends(current_user)) -> list[dict]:
        return erp.purchase_orders()

    @app.get("/api/settings")
    def get_settings(_: User = Depends(current_user)) -> AppSettings:
        return store.get_settings()

    @app.put("/api/settings")
    def put_settings(body: AppSettings, user: User = Depends(manager)) -> AppSettings:
        return store.update_settings(body, user)

    @app.get("/api/audit")
    def audit(_: User = Depends(current_user)) -> list[dict]:
        return store.audit(limit=300)

    @app.post("/api/demo/reset")
    def reset_demo(_: User = Depends(manager)) -> dict:
        if not demo:
            raise HTTPException(404, "Not available")
        return {"invoices": seed(store, erp)}

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    # -- web app (built React bundle) ---------------------------------------

    if (WEB_DIR / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith(("api/", "erp/")):
                raise HTTPException(404)
            candidate = (WEB_DIR / path).resolve()
            if path and candidate.is_file() and WEB_DIR.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(WEB_DIR / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def no_ui() -> PlainTextResponse:
            return PlainTextResponse("Web app not built. Run: npm --prefix frontend ci && npm --prefix frontend run build\n"
                                     "API docs: /api/docs")

    return app


def render_page(pdf: bytes, page: int, scale: float = 1.6) -> bytes | None:
    import io

    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    try:
        if not 0 <= page < len(doc):
            return None
        buf = io.BytesIO()
        doc[page].render(scale=scale).to_pil().save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    finally:
        doc.close()


def app_factory() -> FastAPI:
    return create_app()
