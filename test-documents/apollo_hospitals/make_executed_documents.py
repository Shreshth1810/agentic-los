"""DEMO executed documents for the Apollo Hospitals walk-through (UAT): proposal LOS-261203-FC67, ₹750 Cr term loan,
84 months, MCLR + 1.10%, secured on Apollo Health City, Hyderabad and medical equipment. See ../executed_documents.py.

    python test-documents/apollo_hospitals/make_executed_documents.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from executed_documents import write_all  # noqa: E402

AMOUNT = "Rs 750.00 crore (Rupees Seven Hundred and Fifty Crore)"
SPEC = {
    "name": "Apollo Hospitals Enterprise Limited", "cin": "L85110TN1979PLC008035",
    "case_id": "LOS-261203-FC67", "reference": "SL/LOS-261203-FC67", "amount": AMOUNT,
    "facility_words": "a term loan for 84 months", "facility_title": "Term Loan Facility",
    "terms": [("Facility", "Term loan"), ("Amount", AMOUNT), ("Tenor", "84 months"),
              ("Pricing", "MCLR + 1.10% = 9.50% p.a."),
              ("Purpose", "Hospital expansion (new 500-bed hospital in Pune) and working capital for pharmacy operations"),
              ("Security", "First charge on Apollo Health City, Hyderabad (land & building); hypothecation of medical "
                           "equipment across 73 hospitals; cover 1.69x"),
              ("Covenants", "Current ratio >= 1.25x; Debt/Equity <= 2.5x; DSCR >= 1.20x; cheque returns <= 5 per quarter")],
    "repayment": "The Borrower shall repay the loan in quarterly instalments after a moratorium, maintain the covenants "
                 "above and submit quarterly financial statements and an annual stock and receivables statement.",
    "stamp_state": "Tamil Nadu",
    "security_title": "Security Documents — Memorandum of Entry and Deed of Hypothecation",
    "security_items": ["1. Memorandum of entry recording the deposit of title deeds: first charge by way of equitable "
                       "mortgage on the land and building of Apollo Health City, Hyderabad (market value Rs 850.00 crore).",
                       "2. Deed of hypothecation: first charge on the medical equipment across 73 hospitals (market "
                       "value Rs 420.00 crore).",
                       "Security cover: 1.69x of the facility."],
    "vetted": "the board resolution, the facility agreement, the memorandum of entry, the deed of hypothecation and "
              "the title documents of Apollo Health City, Hyderabad; the title is clear and marketable",
    "insured": "Policy: Industrial All Risks, covering the land and building of Apollo Health City, Hyderabad and the "
               "medical equipment across 73 hospitals, sum insured Rs 1,270.00 crore.",
    "charge_words": "the creation of the charge on the land and building of Apollo Health City, Hyderabad and the "
                    "hypothecation of the medical equipment",
}

if __name__ == "__main__":
    for p in write_all(SPEC, HERE / "executed_documents"):
        print(p)
