"""Without OCR a scanned document reads as blank: the officer is told which ones (B4), but a photo page in a long
annual report is not reported."""

import fitz

from src.engines import document_ocr_engine as ocr


def _pdf(path, scanned, text):
    doc = fitz.open()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
    for _ in range(scanned):
        doc.new_page().insert_image(fitz.Rect(0, 0, 400, 400), pixmap=pix)
    for i in range(text):
        doc.new_page().insert_text((72, 72), f"Statement of profit and loss for the year, page {i}, with figures " * 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))


def test_scanned_documents_are_named_when_ocr_is_missing(tmp_path, monkeypatch):
    _pdf(tmp_path / "banking" / "statement_scan.pdf", scanned=3, text=0)
    _pdf(tmp_path / "financials" / "annual_report.pdf", scanned=1, text=20)        # a cover photo
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    [u] = ocr.unreadable_documents(tmp_path)
    assert u == {"document": "banking/statement_scan.pdf", "pages": [1, 2, 3], "page_count": 3}


def test_nothing_is_reported_when_ocr_works(tmp_path, monkeypatch):
    _pdf(tmp_path / "banking" / "statement_scan.pdf", scanned=3, text=0)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    assert ocr.unreadable_documents(tmp_path) == []
