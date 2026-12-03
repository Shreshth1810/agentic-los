"""A DEMO regulatory-list search report for a new-to-bank prospect, for UAT.

While the CIC / RBI feeds are not connected, the RM uploads the search report for "Regulatory lists: wilful
defaulter, RBI defaulter, CFMC fraud, suits & NCLT" in Data Sources. A real report comes from the bank's CIC
and RBI access; this script writes a clearly labelled stand-in with a clean result, in the layout the reader
(src/flow/acquire/readers.py: read_registries) understands.

    python scripts/make_registry_search_report.py --name "Coforge Limited" --cin L72100HR1992PLC128382
    python scripts/make_registry_search_report.py --name "X Ltd" --cin ... --wilful yes --suits 12.5

Writes test-documents/registry_reports/<CIN>_regulatory_list_search.pdf unless --out is given.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

DEMO = "DEMO DATA for UAT: stands in for the CIC / RBI regulatory-list searches, which are not connected. " \
       "Not a real report on this company."


def build(name: str, cin: str, out: Path, wilful: bool = False, rbi: bool = False, fraud: bool = False,
          suits_cr: float = 0.0, nclt: list[tuple[str, str, str]] | None = None) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    yn = lambda v: "Yes - listed" if v else "No - not listed"   # noqa: E731
    today = date.today().strftime("%d/%m/%Y")
    ss = getSampleStyleSheet()
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title="Regulatory-list search report")
    fields = {"Company Name": name, "CIN": cin, "Search Date": today,
              "Wilful Defaulter (CIC)": yn(wilful), "RBI Defaulter List": yn(rbi),
              "CFMC Fraud Registry (RBI)": "Yes - reported" if fraud else "No - not reported",
              "Suit Filed (Rs Cr)": f"{suits_cr:,.2f}", "NCLT Cases": str(len(nclt or [])) if nclt else "None"}
    flow = [Paragraph("<b>Regulatory-List Search Report</b>", ss["Title"]),
            Paragraph("Wilful defaulter, RBI defaulter list, RBI CFMC fraud registry, suit-filed accounts and NCLT",
                      ss["Normal"]),
            Paragraph(f"<font color='#b45309'>{escape(DEMO)}</font>", ss["Italic"]), Spacer(1, 6 * mm)]
    flow += [Paragraph(escape(f"{k}: {v}"), ss["Normal"]) for k, v in fields.items()]
    if nclt:
        t = Table([["Case", "Forum", "Status"], *[list(r) for r in nclt]], repeatRows=1)
        t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0"))]))
        flow += [Spacer(1, 5 * mm), t]
    flow += [Spacer(1, 6 * mm), Paragraph("Searched by: Credit Administration (demo). Sources: CIC wilful-defaulter "
                                          "list, RBI defaulter list, RBI CFMC, e-Courts and NCLT cause lists.",
                                          ss["Normal"])]
    doc.build(flow)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--name", required=True)
    ap.add_argument("--cin", required=True)
    ap.add_argument("--wilful", choices=["yes", "no"], default="no")
    ap.add_argument("--rbi", choices=["yes", "no"], default="no")
    ap.add_argument("--fraud", choices=["yes", "no"], default="no")
    ap.add_argument("--suits", type=float, default=0.0, help="suit-filed amount, Rs crore")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    out = a.out or root / "test-documents" / "registry_reports" / f"{a.cin.upper()}_regulatory_list_search.pdf"
    path = build(a.name, a.cin.upper(), out, a.wilful == "yes", a.rbi == "yes", a.fraud == "yes", a.suits)
    print(f"Wrote {path} - upload it in Data Sources > Regulatory lists")   # ASCII: the Windows console is cp1252


if __name__ == "__main__":
    main()
