"""The regulatory-list search report a new-to-bank prospect's RM uploads (Data Sources → Regulatory lists)."""

import importlib.util
from pathlib import Path

import pytest

from src.flow.acquire import readers

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("mkreg", ROOT / "scripts" / "make_registry_search_report.py")
mkreg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mkreg)

CIN = "L72100HR1992PLC128382"


def test_a_clean_report_is_read_as_not_on_any_list(tmp_path):
    p = mkreg.build("Coforge Limited", CIN, tmp_path / "r.pdf")
    env = readers.read_source_document("registries", p)
    pay = env["payload"]
    assert pay["wilful_defaulter"] is False and pay["rbi_defaulter_list"] is False and pay["fraud_flag"] is False
    assert pay["suit_filed_amount_cr"] == 0.0 and pay["nclt_cases"] == []
    assert env["identity"]["cin"] == CIN and env["record_type"] == "regulatory_lists"
    assert env["provenance"]["document"] == "r.pdf"


def test_a_listed_company_is_read_as_listed(tmp_path):
    p = mkreg.build("Bad Co Ltd", CIN, tmp_path / "r.pdf", wilful=True, fraud=True, suits_cr=12.5,
                    nclt=[("CP(IB)-101/2026", "NCLT Delhi", "Admitted")])
    pay = readers.read_source_document("registries", p)["payload"]
    assert pay["wilful_defaulter"] is True and pay["fraud_flag"] is True and pay["rbi_defaulter_list"] is False
    assert pay["suit_filed_amount_cr"] == pytest.approx(12.5)
    assert pay["nclt_cases"] == [{"case": "CP(IB)-101/2026", "forum": "NCLT Delhi", "status": "Admitted"}]


def test_a_document_that_states_no_result_is_not_read_as_clean(tmp_path):
    from reportlab.pdfgen import canvas
    p = tmp_path / "blank.pdf"
    c = canvas.Canvas(str(p))
    c.drawString(72, 720, "Company Name: Coforge Limited")
    c.save()
    with pytest.raises(ValueError):
        readers.read_source_document("registries", p)


def test_the_source_now_takes_an_upload():
    from src.core.config_manager import config
    config.load()
    src = next(s for s in config.get("data_sources", "sources") or [] if s["id"] == "registries")
    assert src["upload"]["category"] == "registries"
