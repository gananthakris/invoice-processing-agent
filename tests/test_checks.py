from datetime import date
from decimal import Decimal

from invoice_agent.duplicates import PriorInvoice, check_duplicates, invoice_number_key, vendor_key
from invoice_agent.erp import erp_checks
from invoice_agent.extract import extract_with_rules
from invoice_agent.models import Invoice
from invoice_agent.validation import validate_invoice


def load(sample, name) -> Invoice:
    return Invoice.from_extracted(extract_with_rules(sample(name).decode()))


def failed(checks):
    return {c.name for c in checks if not c.passed}


def test_rules_extractor_reads_every_field(sample):
    inv = load(sample, "01_clean.txt")
    assert inv.vendor_name == "Acme Office Supplies Inc."
    assert inv.invoice_number == "INV-2026-0142"
    assert inv.po_number == "PO-4500"
    assert len(inv.line_items) == 3
    assert inv.tax_rate == Decimal("0.08")
    assert inv.total == Decimal("1425.60")


def test_clean_invoice_passes_math(sample):
    assert failed(validate_invoice(load(sample, "01_clean.txt"))) == set()


def test_line_math_error_is_caught(sample):
    checks = validate_invoice(load(sample, "02_math_error.txt"))
    assert failed(checks) == {"line_item_math"}
    assert "4.20 = 84.00, invoice says 94.00" in next(c.detail for c in checks if c.name == "line_item_math")


def test_tax_and_total_errors_are_caught(sample):
    inv = load(sample, "01_clean.txt").model_copy(update={"tax": Decimal("110.00"), "total": Decimal("1500.00")})
    assert failed(validate_invoice(inv)) == {"tax", "grand_total"}


def test_future_date_and_due_before_invoice(sample):
    inv = load(sample, "01_clean.txt")
    assert "dates" in failed(validate_invoice(inv, today=date(2026, 1, 1)))
    inv = inv.model_copy(update={"due_date": date(2026, 10, 1)})
    assert "dates" in failed(validate_invoice(inv, today=date(2026, 12, 31)))


def test_normalization():
    assert vendor_key("ACME Office Supplies, Inc.") == vendor_key("Acme Office Supplies")
    assert invoice_number_key("INV-2026-0142") == invoice_number_key("inv 2026 142")
    assert invoice_number_key("INV-2026-0142") != invoice_number_key("INV-2026-0157")


def _prior(inv, **kw):
    base = dict(
        id=1, vendor_key=vendor_key(inv.vendor_name), number_key=invoice_number_key(inv.invoice_number),
        invoice_number=inv.invoice_number, invoice_date=inv.invoice_date, total=inv.total, review_status="approved",
    )
    return PriorInvoice(**{**base, **kw})


def test_exact_duplicate(sample):
    first, dup = load(sample, "01_clean.txt"), load(sample, "03_duplicate.txt")
    [c] = check_duplicates(dup, [_prior(first)])
    assert not c.passed and c.severity == "error"


def test_near_duplicate_is_a_warning(sample):
    inv = load(sample, "01_clean.txt")
    [c] = check_duplicates(inv, [_prior(inv, number_key="INV-9999")])
    assert not c.passed and c.severity == "warning"


def test_rejected_invoices_do_not_count_as_duplicates(sample):
    inv = load(sample, "01_clean.txt")
    [c] = check_duplicates(inv, [_prior(inv, review_status="rejected")])
    assert c.passed


def test_erp_clean(sample, erp):
    checks, vendor_id = erp_checks(load(sample, "01_clean.txt"), erp)
    assert failed(checks) == set() and vendor_id == "V-1001"


def test_erp_unknown_vendor(sample, erp):
    checks, vendor_id = erp_checks(load(sample, "04_unknown_vendor.txt"), erp)
    assert failed(checks) == {"vendor_master"} and vendor_id is None


def test_erp_po_over_balance(sample, erp):
    checks, _ = erp_checks(load(sample, "05_po_over_budget.txt"), erp)
    assert failed(checks) == {"purchase_order"}
    assert "exceeds the 3000.00 left" in next(c.detail for c in checks if c.name == "purchase_order")


def test_erp_blocked_vendor_and_missing_po(sample, erp):
    checks, _ = erp_checks(load(sample, "06_blocked_vendor.txt"), erp)
    assert failed(checks) == {"vendor_master", "purchase_order"}


def test_erp_po_for_another_vendor_and_closed(sample, erp):
    inv = load(sample, "05_po_over_budget.txt").model_copy(update={"po_number": "PO-4400"})
    checks, _ = erp_checks(inv, erp)
    detail = next(c.detail for c in checks if c.name == "purchase_order")
    assert "belongs to vendor V-1001" in detail and "closed" in detail
