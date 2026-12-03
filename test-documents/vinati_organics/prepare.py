"""Test pack: Vinati Organics Limited (speciality chemicals → manufacturing; new-to-bank prospect).

    python test-documents/vinati_organics/prepare.py [--no-download]

Real (public/): the FY2025-26 and FY2024-25 annual reports (BSE) and CARE's press release of 8 October 2026.
Figures below are from the audited standalone statements (Board's report, FY2025-26): revenue from operations
₹2,228.22 Cr (FY2025: ₹2,248.10 Cr), PAT ₹487.78 Cr, no borrowings at 31-Mar-2026; exports 56% of turnover (BRSR).
Directors, CFO, company secretary, bankers (Citibank N.A., HDFC Bank), registered office, paid-up capital (₹10.37 Cr),
incorporation (15 June 1989, RoC Mumbai), AGM (23 September 2026) and promoter holding (74.28%) are as published.

Demo (demo/): MCA, KYC, bureau, bank statement and GST documents generated to agree with the above, marked
"UAT DEMO DATA" on every page — PAN, GSTIN, DINs and account numbers are masked demo values; the split of the rated
₹237 Cr fund-based limits between the two bankers, the charge dates and H1 FY2027 growth are illustrative.

Unlike ../prospect_pack.prepare, this pack does not write a storage/demo_registry record: the regulatory-list
search report is uploaded instead (scripts/make_registry_search_report.py), as for a prospect with no feed.
See ../prospect_pack.py for what is real and what is demo.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from prospect_pack import download, make_demo  # noqa: E402

SPEC = {
    "public": {
        "annual_report_fy2026.pdf": "https://www.bseindia.com/xml-data/corpfiling/AttachHis/30a4c42b-d9d5-4ecc-b50b-647f684b7ac8.pdf",
        "annual_report_fy2025.pdf": "https://www.bseindia.com/xml-data/corpfiling/AttachHis/8926e767-7b02-40d7-b3b1-d4380e85c91a.pdf",
        "care_rationale_2026-10.pdf": "https://www.careratings.com/upload/CompanyFiles/PR/202610121008_Vinati_Organics_Limited.pdf",
    },
    "name": "VINATI ORGANICS LIMITED",
    "cin": "L24116MH1989PLC052224",
    "pan": "AAACZ2252V", "gstin": "27AAACZ2252V1ZM",            # masked demo values
    "roc": "RoC-Mumbai", "incorporated": "15/06/1989", "agm": "23/09/2026",
    "address": "B-12 & B-13/1, MIDC Industrial Area, Mahad, Dist. Raigad, Maharashtra 402309",
    "nic": "20119 - Manufacture of organic and inorganic chemical compounds n.e.c.",
    "share_capital_cr": 10.37,
    "directors": [("VINOD SARAF", "Chairman, Executive Director (Promoter)"),
                  ("VINATI SARAF MUTREJA", "Managing Director & CEO (Promoter)"),
                  ("VIRAL SARAF MITTAL", "Director CSR, Executive Director (Promoter)"),
                  ("AMIT THANAWALA", "Whole Time Director"),
                  ("J. C. LADDHA", "Independent Director"), ("MONA BHIDE", "Independent Director"),
                  ("M. LAKSHMI KANTAM", "Independent Director"), ("PRASHANT BARVE", "Independent Director")],
    "signatories": [("Gulshan Kumar Sakhuja", "Chief Financial Officer"),
                    ("Milind A. Wagh", "Company Secretary & Compliance Officer")],
    "promoter": "Vinod Saraf (with promoter group)", "promoter_pct": 74.28,
    "charges": [("Citibank N.A. (CC/PC/bill discounting, hypothecation of current assets)", 137.00, "18/07/2023"),
                ("HDFC Bank Limited (CC/PC/bill discounting, hypothecation of current assets)", 100.00, "05/10/2023")],
    # sanctioned limits add up to the ₹237 Cr rated by CARE; outstanding nil, as the audited borrowings at 31-Mar-2026
    "bureau": [("Citibank N.A.", "CC/PC", 137.00, 0.00, 0, 0, "Standard"),
               ("HDFC Bank Limited", "CC/PC", 100.00, 0.00, 0, 0, "Standard")],
    "bureau_head": {"cmr": "CMR-1", "enquiries": 1},
    "bureau_note": "Sanctioned limits add up to the Rs 237 Cr fund-based bank facilities rated CARE AA+ (Stable) / CARE A1+ "
                   "on 08-Oct-2026; outstanding is nil, as the audited borrowings at 31-Mar-2026 (CARE: almost nil "
                   "fund-based utilisation). The split by lender is illustrative.",
    "revenue_cr": 2228.22, "revenue_prev_cr": 2248.10, "growth": 0.05,
    "gst_rate": 0.08,                      # 18% on the ~44% sold in India; exports (56%) are zero-rated
    "gst_share": 0.98,
    "gst_nature": "Manufacturer and exporter (speciality chemicals: ATBS, IBB, butyl phenols, antioxidants)",
    "gst_note": "Aggregate turnover includes zero-rated exports (about 56% of sales, under LUT); tax is paid on domestic "
                "supplies at 18%. About 2% of revenue from operations (export incentives, scrap) is outside GST turnover.",
    "bank_name": "HDFC Bank Limited", "bank_branch": "HDFC Bank Limited, Corporate Banking, Bandra Kurla Complex, Mumbai",
    "acct_last4": "5531", "opening_balance_cr": 21.6,
}

if __name__ == "__main__":
    if "--no-download" not in sys.argv:
        download(SPEC, HERE)
    print("demo documents in", make_demo(SPEC, HERE / "demo"))
