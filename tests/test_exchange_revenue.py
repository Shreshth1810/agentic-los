"""An exchange filing's revenue is compared only when it is the nine-month column's figure (Infosys Q2 FY2027: the
first number after "Revenue from operations" was note 26, read as ₹26 Cr of nine-month revenue)."""

from src.engines.validation_engine import validate_extracted_revenue_consistency as check


def _ex(**exchange):
    return {"financials": {"audited": {"revenue": [148819.0]}}, "exchange": exchange}


def test_an_unlabelled_revenue_number_is_not_compared():
    assert check("INFY001", _ex(revenue=[26.0, 80676.0, 72182.0])) == []


def test_a_nine_month_figure_is_annualised_and_compared():
    assert check("E1", _ex(nine_month_revenue=111000.0)) == []                   # ×12/9 = 148,000: agrees
    [e] = check("E1", _ex(nine_month_revenue=60000.0))                           # ×12/9 = 80,000: far off
    assert "exchange_9m" in e.description
