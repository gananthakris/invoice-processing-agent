# UAT Test Cases

Each case is a business scenario signed off with the AP team. "Automated" names the test that
covers it (`uv run pytest`). Sample files are in `samples/pdf` and `samples/try`.

| ID | Scenario | Steps | Expected result | Automated |
|---|---|---|---|---|
| UAT-01 | Clean invoice under the limit | Upload `01_acme_clean.pdf` | Auto-approved, no human action, appears in CSV export | `test_seed_routes_every_sample` |
| UAT-02 | Line item arithmetic error | Upload `05_acme_math_error.pdf` | Held: "Line math", shows 20 x 4.20 = 84.00 vs 94.00 | `test_line_math_error` |
| UAT-03 | Tax miscalculated | Upload `13_summit_tax_error.pdf` | Held: "Tax" | `test_tax_error` |
| UAT-04 | Grand total wrong | Upload `20_bluewater_total_error.pdf` | Held: "Grand total" | `test_grand_total_error` |
| UAT-05 | Exact duplicate, different number format | Upload `09_acme_duplicate.pdf` after `01` | Held: duplicate (error) | `test_exact_duplicate_across_number_formats` |
| UAT-06 | Possible duplicate within window | `08` after `06` (same vendor and amount, 2 days apart) | Held: duplicate (warning); passes if window shortened | `test_near_duplicate_is_a_warning_and_window_is_configurable` |
| UAT-07 | Re-uploading the same file | Upload any already-processed sample | Duplicate flagged | `test_reupload_is_caught_as_duplicate` |
| UAT-08 | Unknown vendor | Upload `07_initech_unknown_vendor.pdf` | Held: vendor master, next step "send to onboarding" | `test_erp` |
| UAT-09 | Blocked vendor | Upload `11_globex_blocked_vendor.pdf` | Held: vendor blocked (W-9 expired) | `test_erp` |
| UAT-10 | PO exceeded / wrong vendor / closed | `10`, `19` | Held: purchase order, with reason | `test_erp` |
| UAT-11 | No PO above threshold | `15_summit_missing_po.pdf` | Held; passes if threshold raised to 2000 | `test_po_threshold_is_configurable` |
| UAT-12 | Clean but above auto-approval limit | `12_redline_panel_upgrade.pdf` | Held, chip "Over auto-approval limit" | `test_seed_routes_every_sample` |
| UAT-13 | Two-level approval | Clerk approves #12, then manager | Clerk: moves to *Awaiting manager*; manager: approved | `test_two_level_approval`, `test_manager_gives_final_approval` |
| UAT-14 | Clerk approves within limit | Clerk approves `07` | Approved, note in history | `test_clerk_approves_within_limit_and_correction_needs_note` |
| UAT-15 | Request correction | Request correction without a note, then with | First refused, then *Correction requested* | same as above |
| UAT-16 | Reject, then try to approve | Reject an invoice, approve again | Second action refused (409) | `test_upload_try_sample_and_review_flow` |
| UAT-17 | Settings are manager-only and audited | Clerk edits settings; manager edits | Clerk 403; manager saved and logged | `test_settings_and_reset_are_manager_only`, `test_settings_change_routing` |
| UAT-18 | Prompt injection in invoice | Upload `try_03_northwind_prompt_injection.pdf` | Held for review despite the note; guardrail logged if the model complied | `test_guardrail_blocks_prompt_injection_approval` |
| UAT-19 | AI unavailable | Simulate refusal / budget exhausted | Routed by rules, AP not blocked | `test_refusal_falls_back_to_rules`, `test_daily_ai_limit_falls_back_to_rules` |
| UAT-20 | Access control | Call the API signed out | 401 | `test_requires_login` |
| UAT-21 | Unsupported file | Upload an `.exe` | 415 | `test_upload_rejects_bad_files` |
| UAT-22 | Original document available | Open any invoice | Page preview renders; original PDF opens | `test_document_and_preview` |
| UAT-23 | ERP export | Dashboard → Export approved | CSV of approved invoices only | `test_csv_export_lists_approved_only` |
