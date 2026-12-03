"""DEMO executed documents for a sanctioned proposal (UAT), one per CAD condition.

No real executed documents exist for any borrower in this app, so these stand in for them. Each PDF is labelled
DEMO DATA on every page, names the borrower and carries the words the CAD document agent looks for
(config/flow.yaml → conditions → kind). Signatories, advocates and insurers are given by role only.

A borrower's folder has a small script with a SPEC (name, CIN, sanction reference, terms, security, insured
assets) that calls ``write_all(SPEC, out_dir)``; see apollo_hospitals/ and vinati_organics/.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BANNER = "DEMO DATA FOR UAT — NOT A REAL INSTRUMENT"


def documents(s: dict) -> dict:
    name, cin, ref, amt = s["name"], s["cin"], s["reference"], s["amount"]
    return {
        "accepted_sanction_letter": ("Acceptance of Sanction Letter", [
            f"Ref: {ref}",
            f"We, {name} (CIN {cin}), acknowledge receipt of the sanction letter {ref} and hereby accept the terms "
            "and conditions of the sanction set out below, including the covenants, pricing and security.",
            "TERMS", "For and on behalf of the borrower: Authorised Signatory (as per the board resolution)."]),
        "board_resolution": ("Certified True Copy of the Board Resolution", [
            f"Extract of the minutes of the meeting of the Board of Directors of {name} (CIN {cin}).",
            f"RESOLVED THAT the consent of the Board be and is hereby accorded to borrow {amt} from the Bank by way "
            f"of {s['facility_words']} on the terms of sanction letter {ref}, and to create security as required by "
            "the Bank.",
            "RESOLVED FURTHER THAT the Managing Director and the Company Secretary be and are hereby severally "
            "authorised to sign the facility agreement, security documents and all other documents, and to do all "
            "acts necessary to give effect to this resolution.",
            "Certified true copy — Company Secretary."]),
        "facility_agreement": (f"{s['facility_title']} Agreement", [
            f"This Facility Agreement is made between the Bank (the Lender) and {name} (the Borrower), CIN {cin}.",
            "TERMS", s["repayment"],
            f"Stamp duty: paid as applicable under the Indian Stamp Act / {s['stamp_state']} stamp law; e-stamp "
            "certificate attached. Executed by the Authorised Signatory of the Borrower and the Bank's authorised officer."]),
        "security_documents": (s["security_title"], [
            f"Security created by {name} in favour of the Bank for {amt} under sanction {ref}:",
            *s["security_items"], "Executed by the Authorised Signatory of the Borrower."]),
        "legal_vetting": ("Legal Vetting Report by Panel Advocate", [
            f"To the Bank. Re: {name} — {s['facility_words']} of {amt}, sanction {ref}.",
            f"I, the panel advocate of the Bank, have examined {s['vetted']}.",
            "Vetting opinion: the documents are duly executed and stamped, the signatories are authorised by the "
            "board resolution, and the security is enforceable.",
            "Panel Advocate (name withheld in this demo)."]),
        "insurance": ("Insurance Policy — Charged Assets", [
            f"Insured: {name}. {s['insured']}",
            "Bank clause: the Bank is named as loss payee to the extent of its interest; the policy shall not be "
            "cancelled or altered without 30 days' written notice to the Bank.",
            "Period: 12 months from the date of issue, renewable. Insurer: (name withheld in this demo)."]),
        "charge_filing": ("Charge Registration — Form CHG-1 and CERSAI", [
            f"Company: {name}, CIN {cin}. Charge holder: the Bank. Amount secured: {amt}.",
            f"Form CHG-1 filed with the Registrar of Companies for {s['charge_words']}. SRN: DEMO-0000000.",
            "CERSAI registration of the security interest completed. Asset ID: DEMO-CERSAI-0000."]),
    }


def build(s: dict, out: Path, cid: str, title: str, paras: list[str]) -> Path:
    ss = getSampleStyleSheet()
    path = out / f"{cid}.pdf"
    demo = (f"{BANNER}. Prepared to walk proposal {s['case_id']} through Credit Administration; it is not issued, "
            "signed or stamped by anyone.")

    def banner(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#b42318"))
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.drawString(18 * mm, A4[1] - 12 * mm, BANNER)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{s['reference']} · demo · page {doc.page}")
        canvas.restoreState()

    story = [Paragraph(title, ss["Title"]), Paragraph(s["name"], ss["Heading3"]), Spacer(1, 4 * mm),
             Paragraph(demo, ss["Italic"]), Spacer(1, 5 * mm)]
    for p in paras:
        if p == "TERMS":
            t = Table([[Paragraph(f"<b>{k}</b>", ss["BodyText"]), Paragraph(v, ss["BodyText"])] for k, v in s["terms"]],
                      colWidths=[35 * mm, 135 * mm])
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [t, Spacer(1, 4 * mm)]
        else:
            story += [Paragraph(p, ss["BodyText"]), Spacer(1, 3 * mm)]
    SimpleDocTemplate(str(path), pagesize=A4, topMargin=20 * mm, bottomMargin=18 * mm,
                      title=f"DEMO — {title} — {s['name']}").build(story, onFirstPage=banner, onLaterPages=banner)
    return path


def write_all(s: dict, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    return [build(s, out, cid, title, paras) for cid, (title, paras) in documents(s).items()]
