"""DEMO executed documents for the Vinati Organics walk-through (UAT): proposal LOS-261203-ACB7, ₹150 Cr working
capital (packing credit / export bill discounting), 12 months, MCLR + 0.80%, secured by hypothecation of stock and
book debts. See ../executed_documents.py.

    python test-documents/vinati_organics/make_executed_documents.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from executed_documents import write_all  # noqa: E402

AMOUNT = "Rs 150.00 crore (Rupees One Hundred and Fifty Crore)"
SPEC = {
    "name": "Vinati Organics Limited", "cin": "L24116MH1989PLC052224",
    "case_id": "LOS-261203-ACB7", "reference": "SL/LOS-261203-ACB7", "amount": AMOUNT,
    "facility_words": "a working capital facility (packing credit and export bill discounting) for 12 months",
    "facility_title": "Working Capital Facility",
    "terms": [("Facility", "Working capital: packing credit and export bill discounting"), ("Amount", AMOUNT),
              ("Tenor", "12 months, renewable on review"), ("Pricing", "MCLR + 0.80% = 9.20% p.a."),
              ("Purpose", "Export packing credit and bill discounting for speciality chemicals exports (ATBS, IBB)"),
              ("Security", "Hypothecation of stock and book debts, first pari passu with the working capital lenders; "
                           "cover 5.43x"),
              ("Covenants", "Current ratio >= 1.25x; Debt/Equity <= 2.5x; DSCR >= 1.20x; cheque returns <= 5 per quarter"),
              ("Conditions", "Drawing power against export orders and receivables; limit reviewed after 12 months on "
                             "actual utilisation")],
    "repayment": "Each packing credit is repaid from the proceeds of the export bill it finances, within 180 days; "
                 "the Borrower submits a monthly stock and book-debt statement for drawing power and quarterly results.",
    "stamp_state": "Maharashtra",
    "security_title": "Security Documents — Deed of Hypothecation",
    "security_items": ["Deed of hypothecation: first pari passu charge, with the existing working capital lenders, on "
                       "the stock (raw materials, work in progress, finished goods) and book debts of the Borrower at "
                       "Mahad and Lote, Maharashtra (current assets per the audited balance sheet at 31-Mar-2026: "
                       "Rs 814.53 crore).",
                       "Pari passu letters from Citibank N.A. and HDFC Bank Limited (demo).",
                       "Security cover: 5.43x of the facility."],
    "vetted": "the board resolution, the facility agreement, the deed of hypothecation and the pari passu letters",
    "insured": "Policy: Industrial All Risks (fire and allied perils), covering the stock and book-debt-backed "
               "inventories at the Mahad and Lote works, sum insured Rs 850.00 crore.",
    "charge_words": "the hypothecation of stock and book debts (first pari passu charge)",
}

if __name__ == "__main__":
    for p in write_all(SPEC, HERE / "executed_documents"):
        print(p)
