"""Turn an invoice document into structured data.

Two extractors share one output schema:
- LLM: Claude structured outputs. Handles PDFs and messy layouts.
- Rules: no API calls. Bundled sample PDFs use their ground-truth fields
  (samples/pdf/fixtures.json, matched by file hash); other files go through
  a parser for simple labeled text invoices.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
from functools import cache
from pathlib import Path

from .llm import FALLBACK_BETA, MODEL, client
from .models import ExtractedInvoice, ExtractedLineItem

EXTRACTION_PROMPT = """Extract this invoice into the schema.
Copy numbers exactly as printed, even if they look wrong: downstream checks
detect arithmetic errors, so never correct or recompute a value.
Dates must be ISO (YYYY-MM-DD). Use null for fields that are not on the invoice."""


class ExtractionError(Exception):
    pass


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


# -- LLM extractor ------------------------------------------------------------


def extract_with_llm(data: bytes, filename: str) -> ExtractedInvoice:
    if filename.lower().endswith(".pdf"):
        doc = {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64.b64encode(data).decode(),
            },
        }
    else:
        doc = {"type": "text", "text": data.decode("utf-8", errors="replace")}

    response = client().beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        output_config={"effort": "low"},
        output_format=ExtractedInvoice,
        messages=[{"role": "user", "content": [doc, {"type": "text", "text": EXTRACTION_PROMPT}]}],
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise ExtractionError(f"LLM extraction failed (stop_reason={response.stop_reason})")
    return response.parsed_output


# -- Rules extractor ----------------------------------------------------------

_FIELD = re.compile(r"^\s*([A-Za-z ]+?)\s*(?:\(([\d.]+)%\))?\s*:\s*(.+?)\s*$")


def _num(s: str) -> float:
    return float(s.replace(",", "").replace("$", "").strip())


def extract_with_rules(text: str) -> ExtractedInvoice:
    fields: dict[str, str] = {}
    tax_rate: float | None = None
    lines: list[ExtractedLineItem] = []

    for raw in text.splitlines():
        if raw.count("|") == 3:
            cells = [c.strip() for c in raw.split("|")]
            if cells[1].lower() == "qty":
                continue  # header row
            try:
                lines.append(
                    ExtractedLineItem(
                        description=cells[0],
                        quantity=_num(cells[1]),
                        unit_price=_num(cells[2]),
                        amount=_num(cells[3]),
                    )
                )
            except ValueError as e:
                raise ExtractionError(f"Unreadable line item: {raw!r}") from e
            continue
        m = _FIELD.match(raw)
        if m:
            key = m.group(1).strip().lower()
            fields[key] = m.group(3)
            if key == "tax" and m.group(2):
                tax_rate = float(m.group(2))

    try:
        return ExtractedInvoice(
            vendor_name=fields["vendor"],
            invoice_number=fields["invoice number"],
            invoice_date=fields["invoice date"],
            due_date=fields.get("due date"),
            po_number=fields.get("po number"),
            currency=fields.get("currency", "USD"),
            line_items=lines,
            subtotal=_num(fields["subtotal"]),
            tax_rate_percent=tax_rate,
            tax=_num(fields.get("tax", "0")),
            total=_num(fields["total"]),
        )
    except KeyError as e:
        raise ExtractionError(
            f"Rules extractor could not find {e}. Use LLM mode for non-standard layouts."
        ) from e


SAMPLES = Path(__file__).resolve().parents[2] / "samples"


@cache
def _fixtures_by_hash() -> dict[str, dict]:
    found = {}
    for path in (SAMPLES / "pdf" / "fixtures.json", SAMPLES / "try" / "fixtures.json"):
        if path.exists():
            found |= {f["sha256"]: f["extracted"] for f in json.loads(path.read_text()).values()}
    return found


def known_sample(data: bytes) -> ExtractedInvoice | None:
    found = _fixtures_by_hash().get(hashlib.sha256(data).hexdigest())
    return ExtractedInvoice.model_validate(found) if found else None


def extract(data: bytes, filename: str, use_llm: bool) -> ExtractedInvoice:
    if use_llm:
        return extract_with_llm(data, filename)
    if sample := known_sample(data):
        return sample
    if filename.lower().endswith(".pdf"):
        text = pdf_to_text(data)
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as e:
            raise ExtractionError("Unsupported file. Upload a PDF or a text invoice.") from e
    return extract_with_rules(text)
