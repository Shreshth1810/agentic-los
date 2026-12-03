"""Which data source an uploaded PDF belongs to, so an RM can drop all of a borrower's documents at once.

The file name and the first pages' text are scored against phrases that identify each kind of document (an MCA
master-data extract, an annual report, a bureau report, bank statements, GST returns, a KYC pack, a
regulatory-list search report, a rating rationale). The best score wins when it is clear; otherwise the document is
left for the RM to place with the source's own Upload button — a wrong guess would be read by the wrong agent.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

# source id → (phrases in the text, with a weight; hints in the file name)
SIGNS: dict[str, tuple[list[tuple[str, int]], list[str]]] = {
    "mca": ([("ministry of corporate affairs", 4), ("company master data", 5), ("master data", 2), ("mca21", 4),
             ("index of charges", 4), ("charge holder", 3), ("din", 1), ("date of incorporation", 1),
             ("roc", 1), ("authorised capital", 2), ("paid up capital", 2)],
            ["mca", "master_data", "masterdata", "charges", "roc"]),
    "financials": ([("independent auditor", 4), ("balance sheet", 2), ("statement of profit and loss", 4),
                    ("annual report", 5), ("notes to the financial statements", 4), ("cash flow statement", 3),
                    ("board's report", 3), ("directors' report", 3), ("caro", 2),
                    ("audited financial statements", 5), ("provisional financials", 5), ("profit & loss", 3),
                    ("profit and loss account", 3), ("revenue from operations", 2), ("profit before tax", 2),
                    ("profit after tax", 2)],
                   ["annual_report", "annualreport", "annual-report", "ar_fy", "financial_statements", "afs",
                    "audited"]),
    "bureau": ([("cibil", 5), ("crif", 5), ("experian", 4), ("equifax", 4), ("credit information report", 5),
                ("commercial credit report", 5), ("cmr", 3), ("credit facilities", 1), ("dpd", 2),
                ("crilc", 4), ("commercial bureau", 4), ("bureau report", 4), ("bureau summary", 4)],
               ["cibil", "crif", "bureau", "cmr", "experian", "equifax", "crilc"]),
    "bank_statements": ([("statement of account", 5), ("opening balance", 3), ("closing balance", 3),
                         ("account statement", 4), ("ifsc", 2), ("withdrawal", 1), ("deposit", 1),
                         ("cheque", 1), ("neft", 1), ("rtgs", 1), ("bank statement", 4), ("banking summary", 3)],
                        ["bank_statement", "statement", "banking", "account_statement", "bs_"]),
    "gst": ([("gstr-3b", 5), ("gstr-1", 5), ("gstr 3b", 5), ("gstr1", 4), ("goods and services tax", 3),
             ("gst return", 4), ("taxable value", 2), ("igst", 2), ("cgst", 2), ("sgst", 2), ("gst 3b", 5), ("gst liability", 2), ("gst filing", 3)],
            ["gst", "gstr"]),
    "kyc": ([("certificate of incorporation", 5), ("board resolution", 3), ("permanent account number", 4), ("know your customer", 4),
             ("kyc", 3), ("authorised signator", 3), ("aadhaar", 2), ("proof of address", 2), ("specimen signature", 2)],
            ["kyc", "pan", "coi", "incorporation"]),
    "registries": ([("wilful defaulter", 5), ("cfmc", 5), ("defaulter list", 4), ("fraud registry", 4),
                    ("suit filed", 3), ("suit-filed", 3), ("nclt", 3), ("regulatory-list", 4)],
                   ["registr", "regulatory", "wilful", "defaulter", "cfmc", "nclt"]),
    "rating": ([("rating rationale", 5), ("rating action", 4), ("crisil", 2), ("icra", 2), ("care ratings", 3),
                ("india ratings", 3), ("brickwork", 2), ("acuite", 2), ("outlook", 1), ("reaffirmed", 2)],
               ["rating", "rationale", "crisil", "icra"]),
}

MIN_SCORE = 5          # below this, the document is not recognised
MARGIN = 1.25          # the winner must beat the runner-up by this factor


def score(file_name: str, text: str) -> dict[str, float]:
    name = (file_name or "").lower()
    low = re.sub(r"\s+", " ", (text or "").lower())
    out = {}
    for sid, (phrases, hints) in SIGNS.items():
        s = 0.0
        for p, w in phrases:
            n = len(re.findall(r"(?<![a-z0-9])" + re.escape(p), low))
            s += w * min(n, 3)
        s += 6 * sum(1 for h in hints if h in name)
        out[sid] = s
    return out


def classify(file_name: str, text: str, allowed: Optional[set[str]] = None) -> Optional[str]:
    """The source id the document belongs to, or None when it is not clear."""
    sc = {k: v for k, v in score(file_name, text).items() if allowed is None or k in allowed}
    ranked = sorted(sc.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < MIN_SCORE:
        return None
    if len(ranked) > 1 and ranked[1][1] > 0 and ranked[0][1] < MARGIN * ranked[1][1]:
        return None
    return ranked[0][0]


def classify_pdf(path: Path, file_name: str, allowed: Optional[set[str]] = None, pages: int = 3) -> Optional[str]:
    """The first pages decide; when they are not enough (annual reports open with picture-only covers), the first
    fifteen pages are read."""
    from src.flow.acquire.readers import page_texts
    try:
        texts = page_texts(path)
    except Exception:
        texts = []
    got = classify(file_name, "\n".join(texts[:pages]), allowed)
    if got is None and len(texts) > pages:
        got = classify(file_name, "\n".join(texts[:15]), allowed)
    return got
