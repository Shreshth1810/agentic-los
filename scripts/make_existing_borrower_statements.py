"""DEMO GST returns and bank statements for the existing borrowers (storage/documents/<id>/gst, banking).

The files they replace were one-line "synthetic" notes with no figures, so revenue could never be cross-checked
for an existing borrower. These are built from each borrower's audited revenue on record, in the same format as
the prospect test packs (test-documents/prospect_pack.py) and read by the same readers, and are marked
"UAT DEMO DATA" on every page.

Two weak borrowers get a deliberate gap, so the check is seen to catch something:
    MFL001  Madras Fertilizers   GST turnover ~38% below audited revenue
    PINF001 Pinnacle Infra       GST ~20% below, bank credits ~40% below revenue

    python scripts/make_existing_borrower_statements.py
"""

from __future__ import annotations

import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "test-documents"))

from prospect_pack import _filed, _pdf, _split  # noqa: E402

STATE_CODES = {"Gujarat": "24", "Tamil Nadu": "33", "Maharashtra": "27", "Haryana": "06", "Telangana": "36",
               "Karnataka": "29", "Kerala": "32", "Delhi": "07"}
GST_RATE = {"PHARMA": 0.12, "HEALTHCARE": 0.05, "IT_SERVICES": 0.18, "REAL_ESTATE": 0.05, "TRADING": 0.03,
            "LOGISTICS": 0.12, "HOSPITALITY": 0.18}
GAPS = {"MFL001": {"gst_share": 0.62}, "PINF001": {"gst_share": 0.80, "bank_share": 0.60}}
MON = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]


def _months(fy: int) -> list[str]:
    return [f"{m}-{fy - 1 if i < 9 else fy}" for i, m in enumerate(MON)]


def _jitter(eid: str, n: int, spread: float = 0.08) -> list[float]:
    seed = zlib.crc32(eid.encode())
    return [1 + spread * (((seed >> (i * 3)) % 17) / 16 - 0.5) for i in range(n)]


def make(eid: str, cd: dict, folder: Path) -> dict:
    b = cd["borrower"]
    fin = cd["financials"]
    latest, prior = sorted(fin)[-1], (sorted(fin)[-2] if len(fin) > 1 else None)
    fy = int(latest[-4:])
    rev = float(fin[latest].get("revenue_operating"))
    rev_prev = float(fin[prior].get("revenue_operating")) if prior else rev
    sector = str(getattr(b.sector, "name", b.sector))
    rate = GST_RATE.get(sector, 0.18)
    gap = GAPS.get(eid, {})
    share = gap.get("gst_share", 0.97 + 0.02 * _jitter(eid, 1, 1.0)[0] - 0.02)
    name = b.company_name
    state = STATE_CODES.get(getattr(b, "registered_state", None) or getattr(b, "state", None) or "", "27")
    gstin = f"{state}AAACZ{zlib.crc32(eid.encode()) % 9000 + 1000}{chr(65 + len(eid) % 26)}1Z{len(name) % 10}"

    months = _months(fy)
    taxable = round(rev * share, 2)
    gst = _split(taxable, _jitter(eid, 12))
    common = {"GSTIN": gstin, "Legal Name": name, "Status": "Active", "Date of Registration": "01/07/2017"}
    _pdf(folder / "gst" / "gstr3b_summary.pdf", "GST Returns Summary — GSTR-3B",
         "Goods and Services Tax Network (summary format)", [
             {**common, "Nature of Business": sector.replace("_", " ").title(),
              f"Aggregate turnover FY {fy - 1}-{str(fy)[-2:]} (PAN level, Rs Cr)": f"{taxable:,.2f}",
              f"Aggregate turnover FY {fy - 2}-{str(fy - 1)[-2:]} (PAN level, Rs Cr)": f"{rev_prev * share:,.2f}"},
             f"GSTR-3B FILINGS FY {fy - 1}-{str(fy)[-2:]}",
             [["Return period", "Taxable value (Rs Cr)", "Tax paid (Rs Cr)", "Filed on", "Status"],
              *[[m, f"{v:,.2f}", f"{v * rate:,.2f}", _filed(m), "Filed on time"] for m, v in zip(months, gst)]],
             "Taxable value includes zero-rated (export) and exempt supplies, as aggregate turnover does."])
    _pdf(folder / "gst" / "gstr1_summary.pdf", "GST Returns Summary — GSTR-1 (outward supplies)",
         "Goods and Services Tax Network (summary format)", [
             common, f"GSTR-1 FILINGS FY {fy - 1}-{str(fy)[-2:]}",
             [["Return period", "Outward supplies (Rs Cr)", "Invoices", "Filed on", "Status"],
              *[[m, f"{v:,.2f}", str(int(v * 3) + 120), _filed(m), "Filed on time"] for m, v in zip(months, gst)]]])

    h2 = months[6:]
    credits = _split(rev / 2 * (1 + rate) * gap.get("bank_share", 1.0), _jitter(eid[::-1], 6))
    bal, rows = round(rev * 0.004 + 5, 2), []
    for m, cr in zip(h2, credits):
        dr = round(cr * 0.99, 2)
        close = round(bal + cr - dr, 2)
        rows.append([m, f"{bal:,.2f}", f"{cr:,.2f}", f"{dr:,.2f}", f"{close:,.2f}", str(int(cr * 1.3) + 180), "0"])
        bal = close
    _pdf(folder / "banking" / "bank_statement_6m.pdf", "Statement of Account — Monthly Summary",
         "Collection account (all banks, consolidated summary)", [
             {"Bank": "Consolidated (all banking arrangements)", "Account Holder": name,
              "Account Type": "Current accounts (collection)",
              "Statement Period": f"01/10/{fy - 1} to 31/03/{fy}"},
             "MONTHLY SUMMARY",
             [["Month", "Opening (Rs Cr)", "Credits (Rs Cr)", "Debits (Rs Cr)", "Closing (Rs Cr)", "No. of credits",
               "Returns"], *rows],
             f"Credits include GST collected (about {rate * 100:.0f}%) and are summed across the borrower's banks."])
    return {"eid": eid, "period": latest, "revenue": rev, "gst": taxable, "bank_6m": round(sum(credits), 2)}


def main() -> None:
    from src.application.container import build_container
    companies = build_container().flow.companies
    for f in sorted((ROOT / "storage" / "documents").glob("*/gst/gstr3b_summary.pdf")):
        eid = f.parts[-3]
        cd = companies.get(eid)
        if not cd or not cd.get("financials"):
            print(f"skip  {eid}: no financials on record")
            continue
        r = make(eid, cd, f.parents[1])
        print(f"made  {eid} {r['period']}: revenue {r['revenue']:,.0f}, GST {r['gst']:,.0f}, bank H2 {r['bank_6m']:,.0f}")


if __name__ == "__main__":
    main()
