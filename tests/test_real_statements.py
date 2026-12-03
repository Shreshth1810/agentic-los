"""Real-format bank statements and GST returns: transaction lists in a bank's own layout (rupees, running balance)
and the GST portal's Form GSTR-3B, besides the demo summary format. Built here as PDFs with the layouts' features:
no ruled tables, columns placed by position, newest-first order, Cr/Dr balances, serial-number columns."""

from datetime import date, timedelta
from pathlib import Path

import pymupdf
import pytest

from src.flow.acquire import readers as r


def _pdf(path: Path, lines: list[list[tuple[float, str]]], per_page: int = 45) -> Path:
    doc = pymupdf.open()
    for i in range(0, len(lines), per_page):
        page = doc.new_page(width=842, height=595)
        for j, ln in enumerate(lines[i:i + per_page]):
            for x, s in ln:
                page.insert_text((x, 40 + j * 12), s, fontsize=7)
    doc.save(str(path))
    return path


def _rs(v: float) -> str:
    """Indian grouping: 1,23,45,678.00."""
    whole, frac = f"{v:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + groups + [tail]) + "." + frac if head or groups else f"{tail}.{frac}"


HOLDER = "ACME POLYMERS PRIVATE LIMITED"


def _txns(start: date, days: int):
    """Sales receipts every 3 days, payments every 4, plus credits that are not sales."""
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        if i % 3 == 0:
            out.append((d, f"NEFT CR-HDFC0000123-CUSTOMER {i % 7} LTD-INV{i}", 0, 1_250_000.0))
        if i % 4 == 1:
            out.append((d, f"RTGS DR-SUPPLIER {i % 5}", 900_000.0, 0))
    out.append((start + timedelta(days=20), "TERM LOAN DISBURSEMENT A/C 5521", 0, 50_000_000.0))
    out.append((start + timedelta(days=40), "FD MATURITY PROCEEDS", 0, 5_000_000.0))
    out.append((start + timedelta(days=50), f"NEFT CR-ICIC0000456-{HOLDER}-OWN TRF", 0, 3_000_000.0))
    out.append((start + timedelta(days=60), "CHQ RET INSUFFICIENT FUNDS 000123", 250_000.0, 0))
    return sorted(out, key=lambda t: t[0])


def _expected_sales(txns, months):
    return {m: sum(c for d, n, _, c in txns if c and (d.year, d.month) == m and n.startswith("NEFT CR-HDFC"))
            for m in months}


def hdfc_style(path: Path, newest_first=False) -> tuple[Path, list]:
    """Date | Narration | Ref | Value date | Withdrawal | Deposit | Closing balance, rupees, ascending."""
    start = date(2025, 4, 1)
    txns = _txns(start, 183)                                       # 1 Apr – 30 Sep 2025
    lines = [[(30, "HDFC BANK LTD")], [(30, f"Account Name : {HOLDER}")], [(30, "Account No : 50200012345678")],
             [(30, "Statement From : 01/04/2025 To : 30/09/2025")],
             [(30, "Opening Balance"), (700, _rs(2_000_000.0))],
             [(30, "Date"), (90, "Narration"), (330, "Chq./Ref.No."), (420, "Value Dt"), (500, "Withdrawal Amt."),
              (600, "Deposit Amt."), (700, "Closing Balance")]]
    bal, rows = 2_000_000.0, []
    for d, narr, dr, cr in txns:
        bal += cr - dr
        row = [(30, f"{d:%d/%m/%y}"), (90, narr[:40]), (330, f"{abs(hash(narr)) % 10 ** 12:012d}"), (420, f"{d:%d/%m/%y}")]
        row += [(500, _rs(dr))] if dr else [(600, _rs(cr))]
        row.append((700, _rs(bal)))
        rows.append(row)
    if newest_first:
        rows.reverse()
    return _pdf(path, lines + rows), txns


def sbi_style(path: Path) -> tuple[Path, list]:
    """Sl | Txn date (dd-Mon-yyyy) | Description | Debit | Credit | Balance with Cr/Dr — an overdraft that is
    drawn (Dr balance), newest first."""
    start = date(2025, 4, 1)
    txns = _txns(start, 183)
    lines = [[(30, "State Bank of India")], [(30, f"Account Holder : {HOLDER}")],
             [(30, "Account Number : 00000031234567890")], [(30, "Period : 01-Apr-2025 to 30-Sep-2025")],
             [(30, "Sl"), (60, "Txn Date"), (140, "Description"), (520, "Debit"), (610, "Credit"), (700, "Balance")]]
    bal, rows = -90_000_000.0, []                                   # ₹9 Cr drawn on the overdraft
    opening = bal
    for n, (d, narr, dr, cr) in enumerate(txns, 1):
        bal += cr - dr
        row = [(30, str(n)), (60, f"{d:%d-%b-%Y}"), (140, narr[:44])]
        row += [(520, _rs(dr))] if dr else [(610, _rs(cr))]
        row += [(700, _rs(abs(bal))), (770, "Dr" if bal < 0 else "Cr")]
        rows.append(row)
    rows.reverse()
    rows.append([(60, "Opening Balance"), (700, _rs(abs(opening))), (770, "Dr")])
    return _pdf(path, lines + rows), txns


MONTHS = [(2025, m) for m in range(4, 10)]


@pytest.mark.parametrize("newest_first", [False, True])
def test_a_bank_transaction_list_is_summed_by_month_without_non_sales_credits(tmp_path, newest_first):
    path, txns = hdfc_style(tmp_path / "hdfc.pdf", newest_first)
    p = r.read_bank_statement(path)["payload"]
    assert p["read_method"] == "transactions" and p["account_no"] == "50200012345678"
    assert [m["month"] for m in p["months"]] == [r.month_label(k) for k in MONTHS]
    exp = _expected_sales(txns, MONTHS)
    for m, k in zip(p["months"], MONTHS):
        assert m["credits_cr"] == pytest.approx(exp[k] / 1e7, abs=1e-4), m["month"]
    # the term loan, FD maturity and transfer from its own account are not sales
    assert p["non_sales_credits_cr"] == pytest.approx(5.8, abs=1e-3)
    assert p["returns"] == 1 and p["account_holder"] == HOLDER


def test_an_overdraft_with_cr_dr_balances_serial_numbers_and_month_names(tmp_path):
    path, txns = sbi_style(tmp_path / "sbi.pdf")
    p = r.read_bank_statement(path)["payload"]
    assert len(p["months"]) == 6
    exp = _expected_sales(txns, MONTHS)
    assert p["total_credits_cr"] == pytest.approx(sum(exp.values()) / 1e7, abs=0.01)
    assert p["months"][0]["closing_cr"] < 0                         # drawn: a debit balance


def test_part_months_at_either_end_are_dropped(tmp_path):
    start = date(2025, 4, 15)
    lines = [[(30, f"Account Name : {HOLDER}")], [(30, "Statement From : 15/04/2025 To : 12/10/2025")],
             [(30, "Opening Balance"), (700, "1,00,000.00")]]
    bal = 100_000.0
    for i in range(0, 180, 2):
        d = start + timedelta(days=i)
        bal += 10_000
        lines.append([(30, f"{d:%d/%m/%Y}"), (90, "NEFT CR CUSTOMER"), (600, "10,000.00"), (700, _rs(bal))])
    p = r.read_bank_statement(_pdf(tmp_path / "part.pdf", lines))["payload"]
    assert [m["month"] for m in p["months"]] == ["May-2025", "Jun-2025", "Jul-2025", "Aug-2025", "Sep-2025"]


def test_two_accounts_are_added_month_by_month_and_one_account_twice_counts_once(tmp_path):
    a, txns = hdfc_style(tmp_path / "a.pdf")
    b, _ = sbi_style(tmp_path / "b.pdf")
    pa, pb = (r.read_bank_statement(x)["payload"] for x in (a, b))
    both = r.combine_bank_statements([pa, pb])
    assert both["accounts"] == 2 and len(both["months"]) == 6
    assert both["total_credits_cr"] == pytest.approx(pa["total_credits_cr"] + pb["total_credits_cr"], abs=0.01)
    assert "2 banks" in both["bank"]
    again = r.combine_bank_statements([pa, dict(pa, document="a_copy.pdf")])
    assert again["total_credits_cr"] == pytest.approx(pa["total_credits_cr"], abs=1e-3)


def test_a_statement_that_cannot_be_read_is_named(tmp_path):
    junk = _pdf(tmp_path / "scan_like.pdf", [[(30, "Statement of account")], [(30, "Please see attached image")]])
    p = r.read_bank_statement(junk)["payload"]
    assert p["months"] == [] and p["read_method"] is None
    good, _ = hdfc_style(tmp_path / "good.pdf")
    both = r.combine_bank_statements([r.read_bank_statement(good)["payload"], p])
    assert len(both["months"]) == 6 and both["unread"] == ["scan_like.pdf"]
    assert r.combine_bank_statements([p])["unread"] == ["scan_like.pdf"]


class _FakeLLM:
    name, supports_vision = "fake", False

    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def generate(self, prompt, **_):
        self.prompts.append(prompt)
        return self.answer


def test_an_analysis_report_in_an_unknown_layout_is_read_by_the_ai_model(tmp_path):
    rep = _pdf(tmp_path / "perfios.pdf", [[(30, "Bank Statement Analysis — Monthwise summary (Rs in Lakhs)")],
                                          [(30, "April 2025 inflow 412.5 outflow 400.1")]])
    llm = _FakeLLM('{"amount_unit": "lakh", "monthly": [' + ",".join(
        f'{{"month": "{m}-2025", "credits": 412.5, "debits": 400.1, "closing_balance": 20}}'
        for m in ("Apr", "May", "Jun", "Jul")) + "]}")
    p = r.read_bank_statement(rep, llm)["payload"]
    assert p["read_method"] == "ai" and len(p["months"]) == 4
    assert p["total_credits_cr"] == pytest.approx(16.5, abs=1e-3)              # 4 × 412.5 lakh
    assert r.read_bank_statement(rep)["payload"]["months"] == []                 # without AI: not read, and said


# ── GST: the portal's Form GSTR-3B ───────────────────────────────────────────

GSTIN = "24AAACA1234A1Z5"
MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
       "November", "December"]


def gstr3b(path: Path, fy_start: int, months: list[int], taxable=12_00_00_000.0, filed_day=18) -> Path:
    """One portal-format GSTR-3B per month, in one PDF (as a merged download)."""
    lines = []
    for m in months:
        y = fy_start if m > 3 else fy_start + 1
        lines += [[(30, "Form GSTR-3B")], [(30, "[See rule 61(5)]")],
                  [(30, "Year"), (120, f"{fy_start}-{str(fy_start + 1)[-2:]}")], [(30, "Period"), (120, MON[m - 1])],
                  [(30, "1. GSTIN"), (200, GSTIN)],
                  [(30, "2(a). Legal name of the registered person"), (300, HOLDER)],
                  [(30, "Date of ARN"), (200, f"{filed_day:02d}/{m % 12 + 1:02d}/{y + (m == 12)}")],
                  [(30, "3.1 Details of Outward supplies and inward supplies liable to reverse charge")],
                  [(30, "Nature of Supplies"), (330, "Total Taxable value"), (430, "Integrated Tax"),
                   (520, "Central Tax"), (610, "State/UT Tax"), (700, "Cess")],
                  [(30, "(a) Outward taxable supplies (other than zero rated,")],
                  [(30, "nil rated and exempted)"), (330, _rs(taxable)), (430, _rs(taxable * 0.06)),
                   (520, _rs(taxable * 0.03)), (610, _rs(taxable * 0.03)), (700, "0.00")],
                  [(30, "(b) Outward taxable supplies (zero rated)"), (330, _rs(2_00_00_000.0)), (430, "0.00"),
                   (520, "0.00"), (610, "0.00"), (700, "0.00")],
                  [(30, "(c) Other outward supplies (Nil rated, exempted)"), (330, _rs(50_00_000.0)), (430, "0.00"),
                   (520, "0.00"), (610, "0.00"), (700, "0.00")],
                  [(30, "(d) Inward supplies (liable to reverse charge)"), (330, _rs(9_00_00_000.0)),
                   (430, "0.00"), (520, "0.00"), (610, "0.00"), (700, "0.00")],
                  [(30, "(e) Non-GST outward supplies"), (330, "0.00"), (430, "0.00"), (520, "0.00"), (610, "0.00"),
                   (700, "0.00")]]
    return _pdf(path, lines, per_page=16)


def test_portal_gstr3b_returns_add_up_to_the_year_turnover(tmp_path):
    g = r.read_gst(gstr3b(tmp_path / "3b.pdf", 2024, [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]))
    p = g["payload"]
    assert p["read_method"] == "gstr3b" and p["gstin"] == GSTIN and g["name_found"] == HOLDER
    assert len(p["returns"]) == 12 and p["returns"][0]["period"] == "Apr-2024"
    # (a) 12 Cr + (b) 2 Cr + (c) 0.5 Cr a month; reverse-charge inward supplies (d) are not turnover
    assert p["aggregate_turnover_fy2025_cr"] == pytest.approx(12 * 14.5, abs=0.01)
    assert p["returns"][0]["tax_paid_cr"] == pytest.approx(1.44, abs=1e-3)
    assert p["filing_status"] == "Regular" and p["pending_returns"] == 0


def test_one_pdf_a_month_combined_and_a_part_year_is_not_compared(tmp_path):
    months = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
    each = [r.read_gst(gstr3b(tmp_path / f"3b_{m}.pdf", 2024, [m]))["payload"] for m in months]
    assert all("aggregate_turnover_fy2025_cr" not in p for p in each)          # one month is not a year
    full = r.combine_gst(each + [each[0]])                                     # April uploaded twice
    assert full["aggregate_turnover_fy2025_cr"] == pytest.approx(174.0, abs=0.01) and len(full["returns"]) == 12
    part = r.combine_gst(each[:7])
    assert not r.gst_complete(part) and part["turnover_part_year_months"] == {"fy2025": 7}


def test_late_filed_returns_are_counted(tmp_path):
    p = r.read_gst(gstr3b(tmp_path / "late.pdf", 2024, [4, 5, 6], filed_day=28))["payload"]
    assert p["pending_returns"] == 3 and p["filing_status"] == "Delayed"


def test_a_gstr1_beside_the_gstr3b_is_not_reported_as_unread(tmp_path):
    full = r.read_gst(gstr3b(tmp_path / "3b.pdf", 2024, [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]))["payload"]
    other = r.read_gst(_pdf(tmp_path / "gstr1.pdf", [[(30, "Form GSTR-1 details of outward supplies")]]))["payload"]
    assert r.combine_gst([full, other])["unread"] == []
    assert r.combine_gst([other])["unread"] == ["gstr1.pdf"]


def test_gst_in_an_unknown_layout_is_read_by_the_ai_model(tmp_path):
    doc = _pdf(tmp_path / "gstr9.pdf", [[(30, "Annual return GSTR-9 FY 2024-25")], [(30, "Turnover 174 Cr")]])
    llm = _FakeLLM('{"gstin": "24AAACA1234A1Z5", "legal_name": "ACME POLYMERS PRIVATE LIMITED", '
                   '"financial_year": "2024-25", "aggregate_turnover": 174, "amount_unit": "crore", "returns": []}')
    p = r.read_gst(doc, llm)["payload"]
    assert p["read_method"] == "ai" and p["aggregate_turnover_fy2025_cr"] == 174


def test_demo_summary_files_read_as_before():
    root = Path("storage/documents/APOL001")
    if not root.exists():
        pytest.skip("demo documents not present")
    b = r.read_bank_statement(root / "banking" / "bank_statement_6m.pdf")["payload"]
    assert b["read_method"] == "summary" and len(b["months"]) == 6
    g = r.combine_gst([r.read_gst(f)["payload"] for f in sorted((root / "gst").glob("*.pdf"))])
    assert r.gst_complete(g) and g["unread"] == []


# ── Data Sources: several documents for one source, and what could not be read ──

def _acq(tmp_path):
    from src.flow.acquire.agents import Acquisition
    from tests.test_flow_prospect import FakeClient, FakeSanctions
    cfg = {"sources": [
        {"id": "bureau", "agent": "credit", "label": "Bureau", "mode": "inactive", "upload": {"category": "bureau"}},
        {"id": "bank_statements", "agent": "credit", "label": "Bank statements", "mode": "inactive",
         "upload": {"category": "banking", "multiple": True, "ask": "statements"}},
        {"id": "gst", "agent": "credit", "label": "GST", "mode": "inactive",
         "upload": {"category": "gst", "multiple": True, "ask": "GSTR-3B"}}], "requirements": {}}
    acq = Acquisition(cfg, FakeClient(), tmp_path, sanctions=FakeSanctions())
    ctx = {"name": "Acme Polymers Private Limited", "cin": None, "entity_id": "ACME", "llm": None,
           "docs": tmp_path / "ACME", "plan": {}}
    return acq, ctx


def test_every_account_and_every_month_uploaded_is_read_as_one_record(tmp_path):
    acq, ctx = _acq(tmp_path)
    (ctx["docs"] / "banking").mkdir(parents=True)
    (ctx["docs"] / "gst").mkdir()
    hdfc_style(ctx["docs"] / "banking" / "hdfc.pdf")
    sbi_style(ctx["docs"] / "banking" / "sbi.pdf")
    _pdf(ctx["docs"] / "banking" / "scan.pdf", [[(30, "Statement of account")]])
    for m in [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]:
        gstr3b(ctx["docs"] / "gst" / f"gstr3b_{m:02d}.pdf", 2024, [m])
    s = acq._credit({"ctx": ctx})["sources"]
    bank, gst = s["bank_statements"], s["gst"]
    assert bank["status"] == "read" and len(bank["documents"]) == 3
    assert bank["_record"]["payload"]["accounts"] == 2 and "not read: scan.pdf" in bank["summary"]
    assert gst["status"] == "read" and "FY2025 turnover" in gst["summary"]
    assert gst["_record"]["payload"]["aggregate_turnover_fy2025_cr"] == pytest.approx(174.0, abs=0.01)


def test_statements_that_cannot_be_read_are_said_and_the_check_is_not_passed(tmp_path):
    from src.flow.acquire.agents import verify
    acq, ctx = _acq(tmp_path)
    (ctx["docs"] / "banking").mkdir(parents=True)
    _pdf(ctx["docs"] / "banking" / "scan.pdf", [[(30, "Statement of account")]])
    bank = acq._credit({"ctx": ctx})["sources"]["bank_statements"]
    assert bank["status"] == "read" and bank["summary"].startswith("Monthly credits could not be read from scan.pdf")
    statements = [{"period": "FY2025", "as_of": "2025-03-31", "items": {"revenue_operating": 170.0}, "checks": [],
                   "basis": "standalone", "document": "ar.pdf", "page": {}, "method": "layout"}]
    checks = verify(ctx, {}, {"bank_statements": bank["_record"]}, statements)
    c = next(c for c in checks if c["id"] == "bank_vs_revenue")
    assert c["status"] == "warn" and c["detail"].startswith("Not checked")


def test_a_statement_in_crore_with_month_name_period_reads_every_month(tmp_path):
    lines = [[(30, "STATE BANK OF INDIA")], [(30, "Account Holder: Pinnacle Infrastructure Projects Ltd")],
             [(30, "Account No: 3841F00100125 | Type: Current Account")], [(30, "Period: April 2024 to March 2025")],
             [(30, "Date"), (90, "Description"), (300, "Debit"), (330, "(I"), (345, "Cr)"), (420, "Credit"),
              (450, "(I"), (465, "Cr)"), (540, "Balance"), (575, "(I"), (590, "Cr)")]]
    bal = 12.6
    for i in range(12):
        y, m = (2024, 4 + i) if i < 9 else (2025, i - 8)
        bal += 85.0
        lines.append([(30, f"15-{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m - 1]}-{y % 100}"),
                      (90, "Customer Collections"), (430, "85.00"), (550, f"{bal:.2f}")])
        bal -= 80.0
        lines.append([(30, f"25-{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m - 1]}-{y % 100}"),
                      (90, "Supplier Payments"), (310, "80.00"), (550, f"{bal:.2f}")])
    p = r.read_bank_statement(_pdf(tmp_path / "sbi_cr.pdf", lines))["payload"]
    assert p["account_no"] == "3841F00100125" and len(p["months"]) == 12
    assert p["total_credits_cr"] == pytest.approx(1020.0) and p["months"][0]["month"] == "Apr-2024"


def test_a_sanction_letter_filed_with_the_statements_is_not_reported_as_unread(tmp_path):
    good, _ = hdfc_style(tmp_path / "hdfc.pdf")
    letter = _pdf(tmp_path / "sanction_letter.pdf", [[(30, "Sanction letter")], [(30, "Facility: term loan 750 Cr")]])
    llm = _FakeLLM("{}")
    pl = r.read_bank_statement(letter, llm)["payload"]
    assert pl["not_a_statement"] and llm.prompts == []                         # no AI call on it either
    assert r.combine_bank_statements([r.read_bank_statement(good)["payload"], pl])["unread"] == []


def test_a_summary_across_all_banks_is_not_added_to_an_account_inside_it(tmp_path):
    good, _ = hdfc_style(tmp_path / "hdfc.pdf")
    acct = r.read_bank_statement(good)["payload"]
    whole = {**acct, "document": "all_banks.pdf", "account_no": None, "consolidated": True,
             "bank": "Consolidated (all banking arrangements)"}
    both = r.combine_bank_statements([acct, whole])
    assert both["total_credits_cr"] == pytest.approx(acct["total_credits_cr"]) and both["documents"] == ["all_banks.pdf"]


def test_the_ai_model_is_asked_only_about_documents_code_could_not_read(tmp_path):
    acq, ctx = _acq(tmp_path)
    (ctx["docs"] / "banking").mkdir(parents=True)
    hdfc_style(ctx["docs"] / "banking" / "hdfc.pdf")
    _pdf(ctx["docs"] / "banking" / "analysis_statement.pdf", [[(30, "Bank statement analysis report")]])
    ctx["llm"] = llm = _FakeLLM('{"amount_unit": "crore", "monthly": [' + ",".join(
        f'{{"month": "{m}-2025", "credits": 2, "debits": 1, "closing_balance": 1}}'
        for m in ("Apr", "May", "Jun", "Jul", "Aug", "Sep")) + "]}")
    bank = acq._credit({"ctx": ctx})["sources"]["bank_statements"]
    assert len(llm.prompts) == 1 and "analysis_statement" not in bank["summary"]
    assert bank["_record"]["payload"]["accounts"] == 2
