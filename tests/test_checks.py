from datetime import date
from decimal import Decimal

from invoice_agent.duplicates import PriorInvoice, check_duplicates, invoice_number_key, vendor_key
from invoice_agent.erp import erp_checks
from invoice_agent.extract import extract_with_rules
from invoice_agent.models import Invoice
from invoice_agent.validation import validate_invoice
from conftest import SAMPLES


def failed(checks):
    return {c.name for c in checks if not c.passed}


def test_text_extractor_reads_every_field():
    inv = Invoice.from_extracted(extract_with_rules((SAMPLES / "text" / "example_invoice.txt").read_text()))
    assert (inv.vendor_name, inv.invoice_number, inv.po_number) == ("Acme Office Supplies Inc.", "INV-2026-0142", "PO-4500")
    assert len(inv.line_items) == 3 and inv.tax_rate == Decimal("0.08") and inv.total == Decimal("1425.60")


def test_clean_invoice_passes_math(invoice):
    assert failed(validate_invoice(invoice("01_acme_clean"))) == set()


def test_line_math_error(invoice):
    checks = validate_invoice(invoice("05_acme_math_error"))
    assert failed(checks) == {"line_item_math"}
    assert "20 x 4.20 = 84.00, invoice says 94.00" in next(c.detail for c in checks if c.name == "line_item_math")


def test_tax_error(invoice):
    assert failed(validate_invoice(invoice("13_summit_tax_error"))) == {"tax"}


def test_grand_total_error(invoice):
    assert failed(validate_invoice(invoice("20_bluewater_total_error"))) == {"grand_total"}


def test_tolerance_is_configurable(invoice):
    inv = invoice("01_acme_clean").model_copy(update={"total": Decimal("1425.65")})
    assert "grand_total" in failed(validate_invoice(inv))
    assert "grand_total" not in failed(validate_invoice(inv, tolerance=Decimal("0.10")))


def test_dates(invoice):
    inv = invoice("01_acme_clean")
    assert "dates" in failed(validate_invoice(inv, today=date(2026, 1, 1)))
    inv = inv.model_copy(update={"due_date": date(2026, 10, 1)})
    assert "dates" in failed(validate_invoice(inv, today=date(2026, 12, 31)))


def test_normalization():
    assert vendor_key("ACME Office Supplies, Inc.") == vendor_key("Acme Office Supplies")
    assert invoice_number_key("INV-2026-0142") == invoice_number_key("inv 2026 142")
    assert invoice_number_key("INV-2026-0142") != invoice_number_key("INV-2026-0157")


def _prior(inv, **kw):
    base = dict(id=1, vendor_key=vendor_key(inv.vendor_name), number_key=invoice_number_key(inv.invoice_number),
                invoice_number=inv.invoice_number, invoice_date=inv.invoice_date, total=inv.total, status="approved")
    return PriorInvoice(**{**base, **kw})


def test_exact_duplicate_across_number_formats(invoice):
    [c] = check_duplicates(invoice("09_acme_duplicate"), [_prior(invoice("01_acme_clean"))])
    assert not c.passed and c.severity == "error"


def test_near_duplicate_is_a_warning_and_window_is_configurable(invoice):
    first, second = invoice("06_keystone_boxes"), invoice("08_keystone_near_duplicate")
    [c] = check_duplicates(second, [_prior(first)])
    assert not c.passed and c.severity == "warning"
    [c] = check_duplicates(second, [_prior(first)], window_days=2)
    assert c.passed


def test_rejected_invoices_do_not_count(invoice):
    inv = invoice("01_acme_clean")
    [c] = check_duplicates(inv, [_prior(inv, status="rejected")])
    assert c.passed


def test_erp(invoice, erp):
    checks, vendor_id = erp_checks(invoice("01_acme_clean"), erp)
    assert failed(checks) == set() and vendor_id == "V-1001"
    assert failed(erp_checks(invoice("07_initech_unknown_vendor"), erp)[0]) == {"vendor_master"}
    assert failed(erp_checks(invoice("10_northwind_po_overrun"), erp)[0]) == {"purchase_order"}
    assert failed(erp_checks(invoice("11_globex_blocked_vendor"), erp)[0]) == {"vendor_master", "purchase_order"}
    assert failed(erp_checks(invoice("15_summit_missing_po"), erp)[0]) == {"purchase_order"}
    detail = next(c.detail for c in erp_checks(invoice("19_keystone_wrong_po"), erp)[0] if c.name == "purchase_order")
    assert "belongs to vendor V-1001" in detail and "closed" in detail


def test_po_threshold_is_configurable(invoice, erp):
    inv = invoice("15_summit_missing_po")  # 1,771.20 with no PO
    assert "purchase_order" not in failed(erp_checks(inv, erp, po_required_above=Decimal("2000"))[0])
