"""Audited borrowings vs the credit bureau: drawn is compared with drawn, never with sanctioned limits."""

from datetime import date

from src.engines.validation_engine import validate_debt_vs_bureau
from src.models.canonical_model import FinancialStatement, RiskSeverity


def _fs(debt):
    return FinancialStatement("E1", "FY2026", "standalone", "audited", date(2026, 3, 31), {"total_debt": debt})


def _bureau(rows=None, **totals):
    return {"payload": {"facilities": [{"lender": l, "type": t, "limit_cr": lim, "outstanding_cr": o}
                                       for l, t, lim, o in rows or []], **totals}}


def test_unused_credit_lines_are_not_a_mismatch():
    # Vinati Organics: ₹237 Cr sanctioned by two banks, nothing drawn, no borrowings in the audited accounts
    b = _bureau([("Citibank", "CC/PC", 137, 0), ("HDFC Bank", "CC/PC", 100, 0)], total_exposure_cr=237)
    assert validate_debt_vs_bureau(_fs(0), b) == []


def test_bureau_showing_more_than_the_accounts_is_high():
    b = _bureau([("SBI", "TL", 300, 250), ("HDFC", "CC", 100, 90)], total_exposure_cr=400)
    [e] = validate_debt_vs_bureau(_fs(150), b)
    assert e.exception_code == "XSRC_DEBT_BUREAU_MISMATCH" and e.severity == RiskSeverity.HIGH
    assert "340.00" in e.description and "missing from the accounts" in e.description
    assert validate_debt_vs_bureau(_fs(330), b) == []                       # within 15% (year end vs today)


def test_audited_debt_the_bureau_does_not_carry_is_a_medium_question():
    # Infosys: no bank borrowing in the bureau, ₹3,225 Cr in the audited accounts (leases)
    [e] = validate_debt_vs_bureau(_fs(3225), _bureau(total_outstanding_cr=0.0))
    assert e.severity == RiskSeverity.MEDIUM and "leases" in e.description


def test_guarantees_and_letters_of_credit_are_not_debt():
    b = _bureau([("SBI", "TL", 100, 80), ("SBI", "BG", 60, 60), ("ICICI", "LC", 40, 25)])
    assert validate_debt_vs_bureau(_fs(80), b) == []


def test_without_facility_rows_the_report_total_outstanding_is_used():
    assert validate_debt_vs_bureau(_fs(500), _bureau(total_outstanding_cr=480, total_exposure_cr=900)) == []
    [e] = validate_debt_vs_bureau(_fs(100), _bureau(total_outstanding_cr=480, total_exposure_cr=900))
    assert e.severity == RiskSeverity.HIGH


def test_with_limits_only_debt_above_every_limit_is_a_question():
    assert validate_debt_vs_bureau(_fs(50), _bureau(total_exposure_cr=237)) == []          # headroom is normal
    [e] = validate_debt_vs_bureau(_fs(400), _bureau(total_exposure_cr=237))
    assert "exceed every limit" in e.description and e.severity == RiskSeverity.MEDIUM


def test_tiny_differences_are_noise():
    assert validate_debt_vs_bureau(_fs(0.4), _bureau([("SBI", "CC", 10, 0)])) == []


def test_the_demo_stand_in_copied_from_the_accounts_is_not_compared():
    b = {**_bureau(total_outstanding_cr=47902.84), "provenance": {"via": "demo_file"}}
    assert validate_debt_vs_bureau(_fs(31200), b) == []
    b = {**_bureau([("SBI", "TL", 500, 480)]), "provenance": {"via": "demo_file"}}     # a demo report with lenders
    assert len(validate_debt_vs_bureau(_fs(100), b)) == 1
