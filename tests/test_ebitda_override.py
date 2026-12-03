"""An EBITDA the underwriter normalised (a one-off excluded) is a stated adjustment, not inconsistent data."""

from datetime import date

from src.agents.financial_overrides import apply_verified_overrides
from src.engines.validation_engine import validate_ebitda_consistency
from src.models.canonical_model import FinancialStatement


def test_a_normalised_ebitda_still_reconciles():
    fs = FinancialStatement("E1", "FY2026", "standalone", "audited", date(2026, 3, 31),
                            {"total_income": 1000, "raw_material_cost": 300, "employee_cost": 200,
                             "other_expenses": 100, "ebitda": 400})
    data = {"financials": {"FY2026": fs}}
    apply_verified_overrides(data, {"financials": {"FY2026": {"ebitda": 340}}})
    out = data["financials"]["FY2026"]
    assert out.get("ebitda") == 340 and out.get("ebitda_adjustment") == -60
    assert validate_ebitda_consistency(out) == []


def test_a_broken_statement_is_still_caught():
    fs = FinancialStatement("E1", "FY2026", "standalone", "audited", date(2026, 3, 31),
                            {"total_income": 1000, "raw_material_cost": 300, "employee_cost": 200,
                             "other_expenses": 100, "ebitda": 250})
    assert len(validate_ebitda_consistency(fs)) == 1
