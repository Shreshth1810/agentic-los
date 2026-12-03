"""
Document readers: the fallback when a source's API is inactive. Each reader turns an
uploaded document into the same envelope the API connector would return
(``connectors.envelope``), with ``provenance.via = "document"`` and the page it read.

Reading is deterministic first (statement layouts, label: value forms, tables); the AI
model is used where the layout is unknown or the deterministic reading does not
reconcile, and its reading is accepted only if it passes the same checks.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from src.flow.acquire.connectors import envelope, name_score

log = logging.getLogger(__name__)

NUM = r"\(?-?[\d,]+(?:\.\d+)?\)?|-(?=\s*\|)"


# ── text ─────────────────────────────────────────────────────────────────────

def page_texts(path: Path) -> list[str]:
    """Each page's text, Unicode-normalised: typeset reports use ligatures ("Proﬁt", "ﬁnancial") that would
    otherwise not match the labels."""
    import unicodedata
    import pymupdf
    with pymupdf.open(str(path)) as doc:
        return [unicodedata.normalize("NFKC", p.get_text()) for p in doc]


def joined(text: str) -> str:
    """A page as one line of cells: 'Label | 12 | 1,234 | 5,678 | Next label ...'."""
    return " | ".join(s for s in (re.sub(r"[\t ]+", " ", ln).strip() for ln in text.splitlines()) if s)


def to_num(tok: str) -> float:
    t = tok.strip()
    if t in ("-", ""):
        return 0.0
    neg = t.startswith("(") and t.endswith(")")
    v = float(t.strip("()").replace(",", ""))
    return -v if neg else v


def _doc(path: Path, page: Optional[int] = None, **extra) -> dict:
    return {"via": "document", "document": path.name, "page": page, **extra}


def identity_in(text: str) -> dict:
    """Identifiers printed in a document (to check it is about this borrower)."""
    cin = re.search(r"\b([LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\b", text)
    gstin = re.search(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b", text)
    pan = re.search(r"\bPAN\b[^A-Z0-9]{0,12}([A-Z]{5}\d{4}[A-Z])\b", text) or \
        (re.search(r"\b([A-Z]{5}\d{4}[A-Z])\b", gstin.group(1)[2:12]) if gstin else None)
    return {"cin": cin.group(1) if cin else None, "gstin": gstin.group(1) if gstin else None,
            "pan": pan.group(1) if pan else None}


# ── Financial statements ─────────────────────────────────────────────────────

# "₹ in Mn", "Rs. in Cr", "₹ in lacs" are as common as the words in full (the ₹ glyph often extracts as "B" or "`")
_UNIT = (("lakh", 0.01), ("lac", 0.01), ("crore", 1.0), ("cr", 1.0), ("million", 0.1), ("mn", 0.1),
         ("thousand", 0.0001))
_UNIT_WORD = r"(lakhs?|lacs?|crores?|cr\b|millions?|mn\b|thousands?)"


def _unit(text: str) -> tuple[str, float]:
    low = text.lower()
    m = re.search(r"(?:₹|`|rs\.?|inr|h|b)\s*(?:/\s*)?(?:in\s*)?" + _UNIT_WORD, low) or \
        re.search(r"\bin\s+" + _UNIT_WORD, low) or \
        re.search(r"(lakhs?|crores?|millions?|thousands?)", low)
    word = m.group(1) if m else "crore"
    for k, f in _UNIT:
        if word.startswith(k):
            return {"lac": "lakh", "cr": "crore", "mn": "million"}.get(k, k), f
    return "crore", 1.0


def _score(low_head: str, low: str, kind: str, own: Optional[str] = None, prev: str = "") -> int:
    """``low``: this page and the next; ``own``: this page alone; ``prev``: the end of the page before. The statement's
    figures (its key line) must be on this page; its heading may be on this page, the next, or — when the title is set
    as an image or printed under the previous statement — the page before."""
    low, low_head = low.replace("&", "and"), low_head.replace("&", "and")
    own = (own if own is not None else low).replace("&", "and")
    need = {"bs": ("balance sheet", "total assets"),
            "pl": ("profit and loss", "revenue from operation"),      # "operation" as well as "operations"
            "cf": ("cash flow", "operating activities")}[kind]
    if need[1] not in own and not (kind == "bs" and "balance sheet" in low_head and "non-current assets" in own
                                   and "equity" in low):
        return -99                                  # (IHCL prints the asset total without a "Total assets" label)
    if kind == "pl" and not re.search(r"total income|total revenue", own):
        return -99                                  # a notes page that quotes revenue (ratio analysis, segments)
    if need[0] not in low and need[0] not in prev.replace("&", "and"):
        return -99
    s = 0
    if kind == "bs" and ("total equity" in low or "equity and liabilities" in low):
        s += 3
    if kind == "pl" and "profit before tax" in low:
        s += 3
    if kind == "cf" and "investing activities" in low:
        s += 3
    s += 4 if "standalone" in low_head else 0
    s -= 8 if "consolidated" in low_head else 0
    s -= 5 if ("auditor" in low_head or "report on the audit" in low or "key audit matter" in low) else 0
    s -= 4 if "notes forming part" in low_head else 0
    s -= 6 if re.search(r"notes to (?:the )?(?:standalone |consolidated )?financial statements", low_head) else 0
    title = {"bs": "balance sheet", "pl": "profit and loss", "cf": "cash flow"}[kind]
    s += 3 if title in low_head else 0
    return s


def locate_statements(pages: list[str]) -> dict:
    """Pages of the standalone balance sheet, P&L and cash flow (0-based), by heading."""
    out = {}
    for kind in ("bs", "pl", "cf"):
        best, best_s = None, 0
        for i, t in enumerate(pages):
            low = re.sub(r"\s+", " ", t.lower())
            # the heading area: text before the first figure column; a statement may run onto the next page
            head = low[:900]
            nxt = re.sub(r"\s+", " ", pages[i + 1].lower())[:3000] if i + 1 < len(pages) else ""
            prev = re.sub(r"\s+", " ", pages[i - 1].lower())[-1500:] if i > 0 else ""
            s = _score(head, low + " " + nxt, kind, own=low, prev=prev)
            if s > best_s:
                best, best_s = i, s
        if best is not None:
            out[kind] = best
    if "pl" not in out and "bs" in out:
        # a P&L whose title is drawn as an image has no heading text: the page after the balance sheet that carries
        # the P&L lines
        for i in range(out["bs"] + 1, min(out["bs"] + 4, len(pages))):
            own = re.sub(r"\s+", " ", pages[i].lower())
            if "revenue from operation" in own and "total income" in own and "tax" in own and "total assets" not in own:
                out["pl"] = i
                break
    return out


def _grab(label: str, text: str, start: int = 0, end: Optional[int] = None) -> Optional[tuple[float, float, int]]:
    """(current, previous, position) for the first ``label`` in text[start:end] followed by two figures
    (an optional note number between them is skipped)."""
    pat = re.compile(r"(?:" + label + r")[^|]*(?:\|[^|\d(\-][^|]*){0,2}?\|\s*(?:\d{1,2}(?:\.\d{1,2})?\s*\|\s*)?(" + NUM +
                     r")\s*\|\s*(" + NUM + r")\s*(?=\||$)", re.I)
    m = pat.search(text, start, end if end is not None else len(text))
    if not m:
        return None
    try:
        return to_num(m.group(1)), to_num(m.group(2)), m.start()
    except ValueError:
        return None


def _sections(t: str) -> dict:
    low = t.lower()

    def at(pattern, start=0):
        m = re.compile(pattern, re.I).search(low, start)
        return m.start() if m else None
    nca = at(r"non[- ]current assets")
    ca = at(r"(?<!non-)(?<!non )\bcurrent assets", (nca or 0) + 5)
    ta = at(r"total assets", ca or 0)
    ncl = at(r"non[- ]current liabilities", ta or 0)
    cl = at(r"(?<!non-)(?<!non )\bcurrent liabilities", (ncl or ta or 0) + 5)
    tel = at(r"total equity and liabilities", cl or 0)
    return {"nca": (nca or 0, ca or len(t)), "ca": (ca or 0, ta or len(t)), "eq": (ta or 0, ncl or len(t)),
            "ncl": (ncl or 0, cl or len(t)), "cl": (cl or 0, tel or len(t)), "all": (0, len(t))}


_BS = [  # key, section, label
    ("ppe", "nca", r"property,? plant (?:and|&) equipment"), ("cwip", "nca", r"capital work[- ]?in[- ]?progress"),
    ("intangibles", "nca", r"other intangible assets|intangible assets"), ("goodwill", "nca", r"goodwill"),
    ("rou", "nca", r"right[ -]*of[ -]*use assets"), ("nc_investments", "nca", r"investments"),
    ("inventory", "ca", r"inventories"), ("current_investments", "ca", r"investments"),
    ("trade_receivables", "ca", r"trade receivables"), ("cash", "ca", r"cash and cash equivalents"),
    ("other_bank", "ca", r"bank balances other than"),
    ("total_assets", "all", r"total assets"), ("share_capital", "eq", r"equity share capital|share capital"),
    ("other_equity", "eq", r"other equity"), ("total_equity", "eq", r"total equity(?! and)"),
    ("lt_borrowings", "ncl", r"borrowings"), ("nc_lease", "ncl", r"lease liabilities"),
    ("nc_provisions", "ncl", r"provisions"), ("dtl", "ncl", r"deferred tax liabilities"),
    ("other_ncl", "ncl", r"other non[- ]current liabilities"),
    ("st_borrowings", "cl", r"borrowings"), ("c_lease", "cl", r"lease liabilities"),
    ("payables_msme", "cl", r"micro and small enterprises"),
    ("payables_other", "cl", r"creditors other than micro"),
    ("trade_payables_single", "cl", r"trade payables"),
    ("total_liabilities", "all", r"total liabilities"), ("tel", "all", r"total equity and liabilities"),
]
_PL = [
    ("revenue_operating", r"revenue from operations?"), ("other_income", r"other income"),
    ("total_income", r"total income"), ("materials", r"cost of materials consumed"),
    ("purchases", r"purchases? of stock[- ]in[- ]trade"), ("inventory_change", r"changes in inventories"),
    ("employee_cost", r"employee benefits? expenses?"), ("finance_cost", r"finance costs?"),
    ("depreciation", r"depreciation and amorti[sz]ation"), ("other_expenses", r"other expenses"),
    ("total_expenses", r"total expenses"), ("exceptional", r"exceptional items(?! and)"),
    ("pbt", r"profit\s*/?\s*(?:\(loss\)\s*)?before tax"),
    ("pbt_pre_exceptional", r"profit\s*/?\s*(?:\(loss\)\s*)?before exceptional items? and tax"), ("tax_expense", r"tax expenses?\s*(?:\(\d+\))"),
    ("pat", r"(?:net\s+)?profit\s*/?\s*(?:\(loss\)\s*)?(?:after tax\s+)?for the (?:year|period)"),
]
_CF = [("ocf", r"net cash (?:generated )?from\s*/?\s*\(?(?:used in)?\)?\s*operating activities|"
               r"net cash (?:flow )?(?:generated )?from operating activities"),
       ("capex", r"capital expenditure on property|purchase of property,? plant")]


def _years(text: str) -> list[int]:
    ys = []
    # a table row joins its cells with " | ": "As at March 31, | 2026 | 2025"
    for m in re.finditer(r"31(?:st)?[\s|]*march,?[\s|]*(20\d\d)|march[\s|]*31,?[\s|]*(20\d\d)|31[-/.]0?3[-/.](20\d\d)",
                         text, re.I):
        y = int(next(g for g in m.groups() if g))
        if y not in ys:
            ys.append(y)
    if len(ys) == 1:
        # one dated column and a bare year beside it: "As at March 31, 2026 2025" (Infosys)
        m = re.search(r"(?:march[\s|]*31,?|31(?:st)?[\s|]*march,?)[\s|]*" + str(ys[0]) + r"[\s|]+(20\d\d)\b", text, re.I)
        if m and int(m.group(1)) == ys[0] - 1:
            ys.append(ys[0] - 1)
    return ys[:2]


_ENDS = {"bs": "total equity and liabilities", "pl": "for the year", "cf": "investing activities"}


def statement_text(pages: list[str], loc: dict, kind: str) -> str:
    """The located statement's page, with the next page when the statement runs over."""
    if kind not in loc:
        return ""
    i = loc[kind]
    text = pages[i]
    if _ENDS[kind] not in re.sub(r"\s+", " ", text.lower()) and i + 1 < len(pages):
        text += "\n" + pages[i + 1]
    return joined(text)


def parse_statements(pages: list[str], loc: dict) -> dict:
    """Deterministic reading of the located statement pages: {"years": [cur, prev], "raw": {key: (cur, prev)}}."""
    raw: dict[str, tuple[float, float]] = {}
    bs = statement_text(pages, loc, "bs")
    if bs:
        sec = _sections(bs)
        for key, s, label in _BS:
            a, b = sec[s]
            g = _grab(label, bs, a, b)
            if g:
                raw[key] = (g[0], g[1])
        # the current-assets total: its own label when printed ("Total Current Assets"); else the subtotal printed
        # just before "Total assets" — unless a line such as "Non-current assets held for sale" sits between them
        g = _grab(r"total current assets", bs)
        if g:
            raw["current_assets_subtotal"] = (g[0], g[1])
        else:
            m = re.search(r"\|\s*(" + NUM + r")\s*\|\s*(" + NUM + r")\s*\|\s*total assets", bs, re.I)
            before = bs[max(0, m.start() - 160):m.start()].lower() if m else ""
            if m and "held for sale" not in before:
                raw["current_assets_subtotal"] = (to_num(m.group(1)), to_num(m.group(2)))
    pl = statement_text(pages, loc, "pl")
    if pl:
        start = re.search(r"statement of profit and loss", pl, re.I)
        first = re.search(r"revenue from operations?", pl, re.I)
        # read from the heading, unless the heading is printed under the figures (then from the top)
        s0 = start.start() if start and (not first or start.start() < first.start()) else 0
        for key, label in _PL:
            g = _grab(label, pl, s0)
            if g:
                raw[key] = (g[0], g[1])
        # revenue printed as its parts first (sale of products, other operating revenue), then their total (Cipla)
        g = _grab(r"total revenue from operations?", pl, s0)
        if g:
            raw["revenue_operating"] = (g[0], g[1])
    if "cf" in loc:
        cf = joined(" \n".join(pages[loc["cf"]:loc["cf"] + 2]))
        for key, label in _CF:
            g = _grab(label, cf)
            if g:
                raw[key] = (g[0], g[1])
    years = _years(bs or pl)
    return {"years": years, "raw": raw}


def build_statements(raw: dict, factor: float) -> list[dict]:
    """Canonical line items (₹ crore) for the two columns, in the engine's vocabulary."""
    out = []
    for col in (0, 1):
        def v(k, default=0.0):
            return round(raw[k][col] * factor, 2) if k in raw else default
        it = {}
        it["revenue_operating"] = v("revenue_operating")
        it["other_income"] = v("other_income")
        it["total_income"] = v("total_income") or round(it["revenue_operating"] + it["other_income"], 2)
        it["raw_material_cost"] = round(v("materials") + v("purchases") + v("inventory_change"), 2)
        it["employee_cost"] = v("employee_cost")
        it["other_expenses"] = v("other_expenses")
        it["finance_cost"] = v("finance_cost")
        it["depreciation"] = v("depreciation")
        it["exceptional_items"] = v("exceptional")
        # "Profit before tax"; a P&L that prints only "before exceptional items and tax" adds the exceptional items
        it["pbt"] = v("pbt") if "pbt" in raw else round(v("pbt_pre_exceptional") + it["exceptional_items"], 2)
        it["pat"] = v("pat")
        it["tax_expense"] = v("tax_expense") or round(it["pbt"] - it["pat"], 2)
        if "total_expenses" in raw:
            # Total expenses less finance cost and depreciation is the operating cost whatever the lines are called
            # (cost of rendering services, contract and site expenses, power purchase …); the part not named as
            # employees or other expenses is the direct cost
            operating = round(v("total_expenses") - it["finance_cost"] - it["depreciation"], 2)
            direct = round(operating - it["employee_cost"] - it["other_expenses"], 2)
            if direct > it["raw_material_cost"]:
                it["raw_material_cost"] = direct
            it["ebitda"] = round(it["total_income"] - operating, 2)
        else:
            it["ebitda"] = round(it["total_income"] - it["raw_material_cost"] - it["employee_cost"]
                                 - it["other_expenses"], 2)
        it["ebit"] = round(it["ebitda"] - it["depreciation"], 2)
        it["fixed_assets"] = round(v("ppe") + v("cwip") + v("intangibles") + v("goodwill") + v("rou"), 2)
        it["investments"] = round(v("nc_investments") + v("current_investments"), 2)
        it["inventory"] = v("inventory")
        it["trade_receivables"] = v("trade_receivables")
        it["cash_equivalents"] = round(v("cash") + v("other_bank"), 2)
        it["total_assets"] = v("total_assets")
        it["current_assets"] = v("current_assets_subtotal") or round(
            it["inventory"] + it["trade_receivables"] + it["cash_equivalents"] + v("current_investments"), 2)
        it["total_equity"] = v("total_equity") or round(v("share_capital") + v("other_equity"), 2)
        it["share_capital"] = v("share_capital")
        it["long_term_debt"] = v("lt_borrowings")
        it["short_term_debt"] = v("st_borrowings")
        it["total_debt"] = round(it["long_term_debt"] + it["short_term_debt"], 2)
        it["lease_liabilities"] = round(v("nc_lease") + v("c_lease"), 2)
        ncl = round(v("lt_borrowings") + v("nc_lease") + v("nc_provisions") + v("dtl") + v("other_ncl"), 2)
        it["non_current_liabilities"] = ncl
        tel = v("tel") or it["total_assets"]
        it["current_liabilities"] = round(tel - it["total_equity"] - ncl, 2) if tel else 0.0
        it["trade_payables"] = round(v("payables_msme") + v("payables_other"), 2) or v("trade_payables_single")
        it["working_capital"] = round(it["current_assets"] - it["current_liabilities"], 2)
        it["ocf"] = v("ocf")
        it["capex"] = -abs(v("capex")) if "capex" in raw else 0.0
        it["fcff"] = round(it["ocf"] + it["capex"], 2) if "ocf" in raw else 0.0
        out.append({k: x for k, x in it.items() if x not in (None,)})
    return out


def statement_checks(it: dict) -> list[dict]:
    checks = []
    ta, te, ncl, cl = it.get("total_assets", 0), it.get("total_equity", 0), \
        it.get("non_current_liabilities", 0), it.get("current_liabilities", 0)
    if ta:
        gap = abs(ta - (te + ncl + cl))
        checks.append({"check": "Assets = equity + liabilities", "ok": gap <= max(1.0, ta * 0.002),
                       "detail": f"{ta:,.2f} vs {te + ncl + cl:,.2f}"})
    if it.get("pbt") or it.get("pat"):
        gap = abs(it.get("pbt", 0) - it.get("tax_expense", 0) - it.get("pat", 0))
        checks.append({"check": "PBT − tax = PAT", "ok": gap <= 1.0,
                       "detail": f"{it.get('pbt', 0):,.2f} − {it.get('tax_expense', 0):,.2f} vs {it.get('pat', 0):,.2f}"})
    if it.get("revenue_operating"):
        ok = 0 < it["revenue_operating"] <= it.get("total_income", 0) + 0.01
        checks.append({"check": "Revenue ≤ total income", "ok": ok,
                       "detail": f"{it['revenue_operating']:,.2f} / {it.get('total_income', 0):,.2f}"})
    core = ("revenue_operating", "pat", "total_assets", "total_equity")
    checks.append({"check": "Core figures present", "ok": all(it.get(k) for k in core),
                   "detail": ", ".join(k for k in core if not it.get(k)) or "all present"})
    return checks


_FS_SYSTEM = (
    "You read Indian audited financial statements. Return ONLY a JSON object, no prose. Figures exactly as "
    "printed (no unit conversion), negative numbers for figures in brackets.")
_FS_KEYS = ["revenue_operating", "other_income", "total_income", "materials", "purchases", "inventory_change",
            "employee_cost", "finance_cost", "depreciation", "other_expenses", "exceptional", "pbt", "tax_expense",
            "pat", "ppe", "cwip", "intangibles", "rou", "nc_investments", "current_investments", "inventory",
            "trade_receivables", "cash", "other_bank", "current_assets_subtotal", "total_assets", "share_capital",
            "other_equity", "total_equity", "lt_borrowings", "nc_lease", "nc_provisions", "dtl", "other_ncl",
            "st_borrowings", "c_lease", "payables_msme", "payables_other", "total_liabilities", "tel", "ocf",
            "capex"]


def llm_statements(pages: list[str], loc: dict, llm) -> Optional[dict]:
    """The AI model reads the same pages into the same keys (used when the layout reading does not reconcile)."""
    if llm is None or getattr(llm, "name", "") == "mock":
        return None
    from src.services.observation_narrator import _parse_json_object
    text = "\n\n".join(f"[{k.upper()} page {i + 1}]\n{pages[i][:6000]}" for k, i in loc.items())
    prompt = ("From the statements below return {\"years\": [current_year_end_YYYY, previous_year_end_YYYY], "
              "\"values\": {key: [current, previous]}} for these keys (omit a key that is not printed): "
              + ", ".join(_FS_KEYS) + ". 'tel' is total equity and liabilities; 'lt_' non-current, 'st_' current; "
              "'current_assets_subtotal' is the total of current assets.\n\n" + text)
    try:
        raw = llm.generate(prompt=prompt, system_prompt=_FS_SYSTEM, temperature=0.0, max_tokens=1800)
        data = _parse_json_object(raw)
        vals = {k: (float(v[0]), float(v[1])) for k, v in (data.get("values") or {}).items()
                if k in _FS_KEYS and isinstance(v, (list, tuple)) and len(v) == 2}
        years = [int(str(y)[:4]) for y in (data.get("years") or [])][:2]
        return {"years": years, "raw": vals} if vals else None
    except Exception:
        log.warning("AI reading of the financial statements failed", exc_info=True)
        return None


def statement_pages(path: Path, loc: dict, n_pages: int) -> list[int]:
    """The located statement pages (0-based) and the page after the balance sheet and the P&L (a statement often runs
    over), at most six."""
    idx = set(loc.values()) | {loc[k] + 1 for k in ("bs", "pl") if k in loc and loc[k] + 1 < n_pages}
    return sorted(idx)[:6]


def pages_pdf(path: Path, indices: list[int]) -> bytes:
    """A PDF of just these pages of ``path`` (what Gemini reads: the pages as printed, tables and columns intact)."""
    import pymupdf
    with pymupdf.open(str(path)) as src, pymupdf.open() as out:
        for i in indices:
            out.insert_pdf(src, from_page=i, to_page=i)
        return out.tobytes()


def vision_statements(path: Path, loc: dict, n_pages: int, llm) -> Optional[dict]:
    """Gemini (or any model configured with ``vision: true``) reads the statement pages themselves — not their extracted
    text — into the same keys, with the year columns and the unit as printed (round 8). None when no such model."""
    if llm is None or getattr(llm, "name", "") == "mock" or not getattr(llm, "supports_vision", False):
        return None
    from src.services.observation_narrator import _parse_json_object
    idx = statement_pages(path, loc, n_pages)
    prompt = ("These pages are the STANDALONE balance sheet, statement of profit and loss and cash flow statement of an "
              "Indian company's audited annual report (ignore any consolidated statement). Return "
              "{\"years\": [current_year_end_YYYY, previous_year_end_YYYY], \"unit\": \"the unit printed under the "
              "heading, e.g. crore, lakh, million, thousand\", \"basis\": \"standalone\" or \"consolidated\", "
              "\"values\": {key: [current, previous]}} for these keys (omit a key that is not printed): "
              + ", ".join(_FS_KEYS) + ". 'tel' is total equity and liabilities; 'lt_' non-current, 'st_' current; "
              "'current_assets_subtotal' is the total of current assets; 'revenue_operating' is total revenue from "
              "operations; 'pat' is the profit for the year; 'lt_borrowings' is Borrowings under non-current (financial) "
              "liabilities and 'st_borrowings' Borrowings under current (financial) liabilities — give both whenever "
              "borrowings are printed; 'nc_lease' / 'c_lease' the lease liabilities; 'finance_cost' total finance "
              "costs; 'depreciation' depreciation and amortisation expense. Read each figure from its own row and column.")
    try:
        raw = llm.generate(prompt=prompt, system_prompt=_FS_SYSTEM, temperature=0.0, max_tokens=6000,
                           images=[{"mime": "application/pdf", "data": pages_pdf(path, idx)}])
        data = _parse_json_object(raw)
        vals = {k: (float(v[0]), float(v[1])) for k, v in (data.get("values") or {}).items()
                if k in _FS_KEYS and isinstance(v, (list, tuple)) and len(v) == 2
                and all(isinstance(x, (int, float)) for x in v)}
        years = [int(str(y)[:4]) for y in (data.get("years") or [])][:2]
        return {"years": years, "raw": vals, "unit": str(data.get("unit") or ""),
                "basis": str(data.get("basis") or "").lower(), "pages": [i + 1 for i in idx]} if vals else None
    except Exception:
        log.warning("AI reading of the statement pages of %s failed", path.name, exc_info=True)
        return None


# the figures the two readings must agree on before a reading is called confirmed
_CROSS = ("revenue_operating", "pat", "total_assets", "total_equity", "pbt", "finance_cost", "depreciation")


def read_financial_statements(path: Path, llm=None, pages: Optional[list[str]] = None) -> dict:
    """Both year columns of the standalone statements in an annual report / audited accounts.

    Two independent readings of the located pages (round 8): our layout reading of the extracted text, and the AI
    model reading the pages themselves. Each must reconcile and be plausible. Both pass and agree: "layout, confirmed
    by AI". Both pass and differ: the page reading is used and the difference is recorded for review. Only one
    passes: that one. Neither: the AI model reads the extracted text (the earlier fallback)."""
    pages = pages or page_texts(path)
    loc = locate_statements(pages)
    if "bs" not in loc or "pl" not in loc:
        raise ValueError(f"{path.name}: no balance sheet and statement of profit and loss found")
    # the unit is usually under the heading; some reports print "(All amounts are ₹ in Mn)" at the foot of the page
    heads = " ".join(pages[i][:1500] for i in loc.values())
    unit_word = r"(?:₹|`|rs\.?|inr)\s*(?:in\s*)?(?:lakhs?|lacs?|crores?|cr\b|millions?|mn\b|thousands?)|\bin\s+(?:lakhs?|lacs?|crores?|millions?|thousands?)\b"
    unit, factor = _unit(heads) if re.search(unit_word, heads, re.I) else _unit(" ".join(pages[i] for i in loc.values()))
    head = " ".join(pages[i][:900].lower() for i in loc.values())
    basis = "standalone" if "standalone" in head else ("consolidated" if "consolidated" in head else "standalone")
    parsed = parse_statements(pages, loc)
    method = "layout"
    years_items = build_statements(parsed["raw"], factor)

    def plausible(it: dict) -> bool:
        # a balance sheet can reconcile while the P&L line was misread (round 8: revenue ₹0.21 Cr against a profit of
        # ₹3,220 Cr): revenue must exceed the absolute profit, and a profit of exactly nil is a misreading
        rev, pat = it.get("revenue_operating") or 0, it.get("pat")
        return rev > 0 and pat not in (None, 0) and abs(pat) < rev

    def passes(items: list[dict]) -> bool:
        return len(items) >= 2 and all(c["ok"] for it in items for c in statement_checks(it)) \
            and all(plausible(it) for it in items[:2])

    ok = passes(years_items)
    cross: dict = {}
    vis = vision_statements(path, loc, len(pages), llm)
    if vis:
        v_factor = _unit(vis["unit"])[1] if vis["unit"] and re.search(r"lakh|lac|crore|cr\b|million|mn\b|thousand",
                                                                       vis["unit"], re.I) else factor
        # a field the page reading left out (Madras Fertilizers' current borrowings, ₹1,594 Cr) is taken from the
        # layout reading of the same row, when it has one; the merged reading must still pass the checks
        filled = {k: v for k, v in parsed["raw"].items() if k not in vis["raw"] and k in _FS_KEYS}
        # a balance sheet in order of liquidity (an NBFC's) has one "Borrowings" row: the layout reading finds it under
        # both the non-current and the current heading — the same figures twice are not two borrowings
        for a, b in (("lt_borrowings", "st_borrowings"), ("nc_lease", "c_lease"), ("nc_investments", "current_investments")):
            if parsed["raw"].get(a) is not None and parsed["raw"].get(a) == parsed["raw"].get(b):
                filled.pop(a, None), filled.pop(b, None)
        if filled and v_factor == factor:
            merged = {**vis["raw"], **filled}
            if passes(build_statements(merged, v_factor)):
                vis = {**vis, "raw": merged, "filled_from_layout": sorted(filled)}
        v_items = build_statements(vis["raw"], v_factor)
        if passes(v_items):
            if ok:
                cur, v_cur = years_items[0], v_items[0]
                cross = {k: [cur.get(k), v_cur.get(k)] for k in _CROSS
                         if cur.get(k) is not None and v_cur.get(k) is not None
                         and abs(cur[k] - v_cur[k]) > 0.005 * max(abs(cur[k]), abs(v_cur[k]), 1)}
            if ok and not cross:
                method = "layout, confirmed by AI"
            else:
                parsed = {"years": vis["years"] if len(vis["years"]) == 2 else parsed["years"], "raw": vis["raw"]}
                years_items, method, ok = v_items, "ai (statement pages)", True
                if vis["unit"] and v_factor != factor:
                    unit = _unit(vis["unit"])[0]
    if not ok:
        alt = llm_statements(pages, loc, llm)
        if alt:
            alt_items = build_statements(alt["raw"], factor)
            if all(c["ok"] for it in alt_items for c in statement_checks(it)) and all(plausible(it) for it in alt_items[:2]):
                parsed, years_items, method = {"years": alt["years"] or parsed["years"], "raw": alt["raw"]}, \
                    alt_items, "ai"
    years = parsed["years"]
    if len(years) < 2 and vis and len(vis["years"]) == 2:
        years = vis["years"]                        # the AI model read the column heads the layout reading missed
    if len(years) < 2:
        raise ValueError(f"{path.name}: the statement dates could not be read")
    whole = "\n".join(pages[:6]) + "\n" + "\n".join(pages[i] for i in loc.values())
    statements = []
    for col, y in enumerate(years[:2]):
        it = years_items[col]
        statements.append({"period": f"FY{y}", "as_of": f"{y}-03-31", "basis": basis, "items": it,
                           "checks": statement_checks(it)})
    first = "\n".join(pages[:3])
    # an annual report filed on an exchange opens with a covering letter "To, BSE Limited / National Stock Exchange of
    # India Limited": the addressee is not the company
    names = (re.sub(r"^(?:For|To|M/s\.?|Annual Report(?: \d{4}-\d{2,4})? of)\s+", "", re.sub(r"\s+", " ", m.group(1))).strip()
             for m in re.finditer(r"([A-Z][A-Za-z&().\- ]{3,80}(?:\n[A-Za-z&().\- ]{2,60})?(?:LIMITED|Limited|LTD|Ltd\.?))", first))
    name = next((n for n in names if not _EXCHANGE.search(n)), None)
    return {"document": path.name, "pages": {k: i + 1 for k, i in loc.items()}, "unit": unit, "basis": basis,
            "method": method, "statements": statements, "identity": identity_in(whole),
            "name_found": name,
            # where the two readings differed (layout, AI from the pages): kept for the officer and the audit trail
            "cross_check": {k: {"layout": a, "ai_pages": b} for k, (a, b) in cross.items()},
            "filled_from_layout": (vis or {}).get("filled_from_layout") or [] if method.startswith("ai (") else []}


_EXCHANGE = re.compile(r"\b(?:BSE|National Stock Exchange|Stock Exchange|Metropolitan Stock Exchange|National Securities "
                       r"Depository|Central Depository|Securities and Exchange Board)\b", re.I)


# ── Rating rationale (ICRA / CRISIL / CARE / India Ratings) ──────────────────

_RATING = r"(\[ICRA\]\s?[A-D]{1,3}[+-]?|CRISIL\s?[A-D]{1,3}[+-]?|CARE\s?[A-D]{1,3}[+-]?|IND\s?[A-D]{1,3}[+-]?)"


def read_rating(path: Path, pages: Optional[list[str]] = None) -> dict:
    pages = pages or page_texts(path)
    text = "\n".join(pages)
    flat = re.sub(r"\s+", " ", text)
    agency = next((a for a in ("ICRA", "CRISIL", "CARE", "India Ratings") if a.lower() in flat.lower()[:3000]), None)
    d = re.search(r"((?:January|February|March|April|May|June|July|August|September|October|November|December)"
                  r"\s+\d{1,2},\s+20\d\d)", flat)
    # "[ICRA]AA (Stable)", "CARE AA+; Stable", "CRISIL AA/Stable", "Crisil AAA/Stable" (CRISIL's style since 2025),
    # "CARE AA+ (RWN)" (on rating watch). The long-term rating is the first one in the rating table at the top, after
    # "Long-term" — not any rating quoted later in the text (round 8: PNC read as another entity's "CARE AAA").
    outlook = r"\s*(?:\(|;|/)\s*(Stable|Positive|Negative|Developing|RWN|RWP|RWD|Rating Watch[^)]{0,40})\)?"
    lt = re.search(r"long[- ]term[^.]{0,200}?" + _RATING + r"(?:" + outlook + r")?", flat[:4000], re.I) \
        or re.search(_RATING + outlook, flat, re.I)
    st = re.search(r"(\[ICRA\]\s?A1\+?|CRISIL\s?A1\+?|CARE\s?A1\+?|IND\s?A1\+?)", flat)
    action = re.search(r"(reaffirmed|upgraded|downgraded|assigned|withdrawn)", flat[:2500], re.I)
    total = re.search(r"Total\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})", flat)
    facilities = []
    for m in re.finditer(r"(Long[- ]term|Short[- ]term|Long[- ]term\s*/\s*Short[- ]term)\s*[–-]\s*([A-Za-z \-–]+?)\s+"
                         r"([\d,]+\.\d{2})\s+([\d,]+\.\d{2})", flat[:4000]):
        facilities.append({"tenure": m.group(1), "instrument": m.group(2).strip(" –-"),
                           "previous_cr": to_num(m.group(3)), "current_cr": to_num(m.group(4))})
    total_bank = None
    if not facilities:
        # CARE's table: facility · regulator · amount (₹ crore) · rating · action
        for m in re.finditer(r"((?:Long[- ]term|Short[- ]term|Long[- ]term\s*/\s*Short[- ]term)\s+bank\s+facilities|"
                             r"Commercial\s+paper(?:\s*\([^)]*\))?|Non[- ]convertible\s+debentures)\s+(?:RBI|SEBI)?\s*"
                             r"([\d,]+\.\d{2})\s+(CARE\s?[A-D][A-D1]*[+-]?)", flat[:4000], re.I):
            kind = m.group(1).strip()
            facilities.append({"tenure": "Short-term" if re.match(r"short|commercial", kind, re.I) else "Long-term",
                               "instrument": kind, "previous_cr": None, "current_cr": to_num(m.group(2)),
                               "rating": m.group(3)})
        if facilities and not total:
            bank = [f["current_cr"] for f in facilities if "bank" in f["instrument"].lower()]
            total_bank = round(sum(bank), 2) if bank else None
    strengths = _headings(flat, "Credit strengths", "Credit challenges")
    challenges = _headings(flat, "Credit challenges", "Environmental and social risks|Liquidity position")
    liquidity = re.search(r"Liquidity position:\s*(\w+)", flat)
    lt_rating = re.sub(r"^(crisil|care|ind)(?=\s|$)", lambda m: m.group(1).upper(), lt.group(1), flags=re.I) if lt else None
    lt_outlook = (lt.group(2) or "").strip() or None if lt else None
    payload = {"rating_agency": agency,
               "long_term_rating": (f"{lt_rating} ({lt_outlook})" if lt_outlook else lt_rating) if lt else None,
               "outlook": lt_outlook, "short_term_rating": st.group(1) if st else None,
               "last_action": (action.group(1).capitalize() if action else None), "action_date": d.group(1) if d else None,
               "total_rated_cr": to_num(total.group(2)) if total else total_bank,
               "rated_facilities": facilities,
               "key_strengths": strengths, "key_challenges": challenges,
               "liquidity": liquidity.group(1) if liquidity else None}
    return {"payload": payload, "identity": identity_in(text), "page": 1,
            "name_found": (re.search(r"\n?([A-Z][A-Za-z&().\- ]{3,80}Limited)\s*:", flat) or [None, None])[1]}


def _headings(flat: str, start: str, end: str) -> list[str]:
    s = re.search(start, flat)
    if not s:
        return []
    e = re.search(end, flat[s.end():])
    block = flat[s.end(): s.end() + (e.start() if e else 4000)].strip()
    heads = re.findall(r"(?:^|[.:]\s+)([A-Z][A-Za-z ,/&'()\-]{12,140}?)\s+–\s+(?=[A-Z])", block)
    return [h.strip() for h in heads][:6]


# ── Structured forms: label: value ───────────────────────────────────────────

def form_fields(text: str) -> dict:
    out = {}
    for ln in text.splitlines():
        m = re.match(r"\s*([A-Za-z][A-Za-z0-9 ()/&.,'\-]{2,70}?)\s*:\s*(.+?)\s*$", ln)
        if m and m.group(1).strip().lower() not in out:
            out[m.group(1).strip().lower()] = m.group(2).strip()
    return out


def pdf_tables(path: Path) -> list[list[list[str]]]:
    """Ruled tables in a PDF (PyMuPDF table finder), each as rows of cell strings."""
    import pymupdf
    out = []
    with pymupdf.open(str(path)) as doc:
        for page in doc:
            try:
                found = page.find_tables()
            except Exception:
                continue
            for t in found.tables:
                rows = [[re.sub(r"\s+", " ", str(c or "")).strip() for c in r] for r in t.extract()]
                if rows:
                    out.append(rows)
    return out


def table_rows(tables: list, header_words: tuple[str, ...], ncols: int) -> list[list[str]]:
    """The data rows of the first table whose header row contains all ``header_words``."""
    for t in tables:
        head = " ".join(t[0]).lower()
        if all(w in head for w in header_words):
            return [r[:ncols] for r in t[1:] if len(r) >= ncols and any(c for c in r)
                    and not r[0].lower().startswith(("total", "note", "source"))]
    return []


def _f(fields: dict, *keys, num=False):
    for k in keys:
        for fk, v in fields.items():
            if fk.startswith(k):
                if num:
                    m = re.search(r"-?[\d,]+(?:\.\d+)?", v)
                    return to_num(m.group(0)) if m else None
                return v
    return None


def _score_num(v):
    """A numeric bureau score (e.g. 300–900); a rank such as CMR-2 is not a score."""
    m = re.fullmatch(r"\s*(\d{3})\s*", str(v or ""))
    return int(m.group(1)) if m else None


def llm_fields(text: str, spec: dict, llm, what: str) -> dict:
    """The AI model reads a document of unknown layout into ``spec`` ({field: description})."""
    if llm is None or getattr(llm, "name", "") == "mock":
        return {}
    from src.services.observation_narrator import _parse_json_object
    prompt = (f"Document: {what}. Return ONLY a JSON object with these keys (null when not stated):\n"
              + json.dumps(spec, indent=1) + "\n\nDocument text:\n" + text[:14000])
    try:
        return _parse_json_object(llm.generate(prompt=prompt, system_prompt="You extract facts from banking "
                                               "documents. Never guess a value that is not printed.",
                                               temperature=0.0, max_tokens=1500)) or {}
    except Exception as e:
        from src.core.llm_provider import LLMUnavailableError
        log.warning("AI reading of %s failed", what, exc_info=not isinstance(e, LLMUnavailableError))
        return {}


def read_mca(path: Path, llm=None) -> dict:
    text = "\n".join(page_texts(path))
    tables = pdf_tables(path)
    f = form_fields(text)
    directors = [{"din": r[0], "name": r[1].title(), "designation": r[2]}
                 for r in table_rows(tables, ("din", "name", "designation"), 3) if r[1]]
    charges = [{"charge_id": r[0], "charge_holder": r[1], "amount_cr": to_num(r[2]), "created_on": r[3],
                "status": r[4]} for r in table_rows(tables, ("charge id", "charge holder", "amount"), 5)]
    payload = {"cin": _f(f, "cin"), "company_name": _f(f, "company name"), "roc": _f(f, "roc"),
               "company_class": _f(f, "class of company"), "company_category": _f(f, "company category"),
               "date_of_incorporation": _f(f, "date of incorporation"),
               "registered_office": _f(f, "registered address", "registered office"),
               "registered_state": _f(f, "state"), "email": _f(f, "email"),
               "listing_status": _f(f, "whether listed", "listing status"),
               "status": _f(f, "company status", "status"), "nic_code": _f(f, "main division", "nic"),
               "industrial_class": _f(f, "industrial class", "activity description"),
               "paid_up_capital_inr": _f(f, "paid up capital", num=True),
               "authorized_capital_inr": _f(f, "authorised capital", "authorized capital", num=True),
               "last_agm_date": _f(f, "date of last agm"), "last_balance_sheet_date": _f(f, "date of balance sheet"),
               "directors": directors, "charges": charges}
    if not payload["cin"] and llm is not None:
        payload.update({k: v for k, v in llm_fields(text, {
            "cin": "Corporate Identification Number", "company_name": "registered name",
            "date_of_incorporation": "date of incorporation", "registered_office": "registered office address",
            "status": "company status", "listing_status": "Listed / Unlisted"}, llm, "MCA master data").items() if v})
    return {"payload": payload, "identity": identity_in(text), "name_found": payload["company_name"], "page": 1}


def read_kyc(path: Path, llm=None) -> dict:
    text = "\n".join(page_texts(path))
    tables = pdf_tables(path)
    f = form_fields(text)
    signatories = [{"name": r[0], "designation": r[1], "id_verified": r[2], "status": r[3]}
                   for r in table_rows(tables, ("name", "designation", "verified", "status"), 4)]
    owners = [{"name": r[0], "holding_pct": to_num(r[1].rstrip("%")), "basis": r[2]}
              for r in table_rows(tables, ("beneficial owner", "holding", "basis"), 3)]
    payload = {"pan": _f(f, "pan"), "cin": _f(f, "cin"), "gstin": _f(f, "gstin"),
               "company_name": _f(f, "company name", "name of entity"),
               "incorporation_certificate": _f(f, "certificate of incorporation"),
               "registered_office": _f(f, "registered office", "address"),
               "kyc_status": _f(f, "kyc status"), "verified_on": _f(f, "verified on", "date of verification"),
               "risk_category": _f(f, "risk category", "customer risk"),
               "authorised_signatories": signatories, "beneficial_owners": owners}
    if not payload["pan"] and llm is not None:
        payload.update({k: v for k, v in llm_fields(text, {
            "pan": "PAN of the company", "cin": "CIN", "company_name": "name", "kyc_status": "KYC status",
            "registered_office": "registered office"}, llm, "KYC pack").items() if v})
    return {"payload": payload, "identity": identity_in(text), "name_found": payload["company_name"], "page": 1}


def read_bureau(path: Path, llm=None) -> dict:
    text = "\n".join(page_texts(path))
    tables = pdf_tables(path)
    f = form_fields(text)
    facilities = []
    for r in table_rows(tables, ("lender", "facility", "sanctioned", "outstanding"), 7):
        facilities.append({"lender": r[0], "type": r[1], "limit_cr": to_num(r[2]), "outstanding_cr": to_num(r[3]),
                           "overdue_cr": to_num(r[4]), "dpd": int(to_num(r[5])), "classification": r[6]})
    payload = {"bureau": _f(f, "bureau"), "report_date": _f(f, "report date", "date of report"),
               "entity_name": _f(f, "borrower name", "entity name", "name"), "pan": _f(f, "pan"),
               "cmr_rank": _f(f, "cmr rank", "rank"),
               "credit_score": _score_num(_f(f, "credit score", "commercial score", "score")),
               "score_band": _f(f, "cmr rank", "rank"), "score_description": _f(f, "rank description", "description"),
               "total_lenders": len({x["lender"] for x in facilities}) or _f(f, "number of lenders", num=True),
               "total_exposure_cr": round(sum(x["limit_cr"] for x in facilities), 2) or _f(f, "total sanctioned", num=True),
               "total_outstanding_cr": round(sum(x["outstanding_cr"] for x in facilities), 2),
               "dpd_status": "Standard" if facilities and all(x["dpd"] == 0 for x in facilities) else
               (_f(f, "dpd status") or ("Overdue" if facilities else None)),
               "max_dpd_last_12m": max((x["dpd"] for x in facilities), default=0) if facilities else
               _f(f, "max dpd", num=True),
               "worst_status_12m": _f(f, "worst status"), "suit_filed_amount_cr": _f(f, "suit filed", num=True) or 0.0,
               "wilful_defaulter": str(_f(f, "wilful defaulter") or "No").strip().lower().startswith("y"),
               "enquiries_last_6m": _f(f, "enquiries", num=True), "facilities": facilities}
    if not facilities and llm is not None:
        payload.update({k: v for k, v in llm_fields(text, {
            "credit_score": "CMR rank or score", "total_exposure_cr": "total sanctioned (Rs crore)",
            "dpd_status": "worst delinquency status", "wilful_defaulter": "true/false",
            "suit_filed_amount_cr": "suit-filed amount (Rs crore)"}, llm, "commercial bureau report").items() if v})
    return {"payload": payload, "identity": identity_in(text), "name_found": payload["entity_name"], "page": 1}


# ── Bank statements and GST returns: the demo summary format, real layouts, then the AI model ────────────────────
#
# A real statement is a list of transactions in the bank's own layout, in rupees; a real GSTR-3B is the portal's
# form, one per month. Both are read in code (sums must be exact); the AI model is the fallback for layouts the code
# cannot read, such as a bank-statement analysis report or a GSTR-9. Whatever is not read is said, not skipped.

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_AMOUNT = re.compile(r"^-?(?:\d{1,3}(?:,\d{2,3})+|\d+)\.\d{2}(?:\(?(?:cr|dr)\)?)?$", re.I)
_CRDR = re.compile(r"^\(?(cr|dr)\)?\.?$", re.I)
# credits that are not sales: reversals and refunds, loans drawn, deposits maturing, interest, money of its own
_NOT_SALES = re.compile(
    r"revers|\brev\b|\brefund|\breturn|\brtn\b|\bloan\b|disburs|\bdisb\b|\btl\b|\bwcdl\b|\bfd\b|fixed deposit|"
    r"term deposit|\btd\b|maturity|premat|sweep|\bmod\b|interest|\bint\.?\s*(?:pd|paid|cr|credit)|\bself\b|"
    r"own a/?c|own account|inter[- ]?(?:co|company|corporate)|\bicd\b|share capital|capital infusion|"
    r"unsecured loan|tax refund", re.I)
_RETURNED = re.compile(r"insuff|bounce|dishono|chq ret|cheque ret|i/w ret|o/w ret|ret chq|returned unpaid", re.I)


def month_key(label) -> Optional[tuple[int, int]]:
    """'Oct-2025', 'October 2025', '10/2025', '2025-10' → (2025, 10)."""
    t = str(label or "").strip().lower()
    m = re.match(r"([a-z]{3})[a-z]*[\s\-'/,]*(\d{2,4})$", t)
    if m and m.group(1) in MONTHS:
        y = int(m.group(2))
        return (y + 2000 if y < 100 else y), MONTHS.index(m.group(1)) + 1
    m = re.match(r"(\d{1,2})[/\-](\d{4})$", t) or None
    if m:
        return int(m.group(2)), int(m.group(1))
    m = re.match(r"(\d{4})[/\-](\d{1,2})$", t)
    return (int(m.group(1)), int(m.group(2))) if m else None


def month_label(k: tuple[int, int]) -> str:
    return f"{MONTHS[k[1] - 1].title()}-{k[0]}"


def parse_date(tok: str) -> Optional[date]:
    """A statement date: 05/04/2025, 05-04-25, 05.04.2025, 05-Apr-2025, 05 Apr 2025, 2025-04-05."""
    t = re.sub(r"\s+", " ", str(tok or "").strip().lower().replace(",", " "))
    for rx, order in ((r"(\d{1,2})[/\-. ](\d{1,2})[/\-. ](\d{2,4})", "dmy"),
                      (r"(\d{1,2})[/\-. ]?([a-z]{3})[a-z]*[/\-. ]?(\d{2,4})", "dMy"),
                      (r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd")):
        m = re.fullmatch(rx, t)
        if not m:
            continue
        a, b, c = m.groups()
        try:
            if order == "ymd":
                return date(int(a), int(b), int(c))
            mon = MONTHS.index(b) + 1 if order == "dMy" else int(b)
            y = int(c)
            return date(y + 2000 if y < 100 else y, mon, int(a))
        except (ValueError, IndexError):
            return None
    return None


def _unit_factor(text: str, default: float = 1e-7) -> float:
    """Rupees → crore. A statement that says it is in crore or lakh is scaled accordingly."""
    head = text[:3000].lower()
    cur = r"(?:rs\.?|inr|₹|`|i)?"                         # the rupee sign often comes out as ` or I in PDF text
    if re.search(rf"(?:rs\.?|inr|₹)\s*(?:in\s*)?(?:cr\b|crore)|\(\s*{cur}\s*(?:in\s*)?(?:cr|crores?)\s*\)|in crores?",
                 head):
        return 1.0
    if re.search(rf"(?:rs\.?|inr|₹)\s*(?:in\s*)?(?:lakhs?|lacs?)|\(\s*{cur}\s*(?:in\s*)?(?:lakhs?|lacs?)\s*\)|"
                 r"in (?:lakhs?|lacs)", head):
        return 0.01
    return default


def _lines(path: Path) -> list[list[tuple[float, str]]]:
    """Each printed line as [(x, word)], in reading order: statements without ruled tables are read this way."""
    import pymupdf
    out = []
    with pymupdf.open(str(path)) as doc:
        for page in doc:
            rows: list[tuple[float, list]] = []
            for w in sorted(page.get_text("words"), key=lambda w: (w[1] + w[3]) / 2):
                y = (w[1] + w[3]) / 2
                if rows and abs(y - rows[-1][0]) <= 2.5:     # words within ~2.5pt of each other share a line
                    rows[-1][1].append((w[0], w[2], w[4]))
                else:
                    rows.append((y, [(w[0], w[2], w[4])]))
            out += [[((x0 + x1) / 2, s) for x0, x1, s in sorted(ws)] for _, ws in rows]
    return out


def _holder_words(name: Optional[str]) -> list[str]:
    stop = {"private", "pvt", "limited", "ltd", "the", "and", "co", "company", "india", "m/s", "ms", "llp", "inc"}
    return [w for w in re.findall(r"[a-z0-9]+", str(name or "").lower()) if w not in stop and len(w) > 1][:2]


def bank_transactions(path: Path, holder: Optional[str] = None) -> dict:
    """A statement as a list of transactions, in any bank's layout: each dated line with an amount and a running
    balance. Credit or debit is told by the balance moving (or by the column it sits under, or a Cr/Dr mark), so the
    column names need not be known. Amounts are in rupees unless the statement says otherwise."""
    lines = _lines(path)
    flat = "\n".join(" ".join(s for _, s in ln) for ln in lines)
    factor = _unit_factor(flat)
    own = _holder_words(holder)
    cols: dict[str, float] = {}
    txns, opening = [], None
    for ln in lines:
        words = [s for _, s in ln]
        low = " ".join(words).lower()
        if "balance" in low and re.search(r"credit|deposit|\bcr\b", low) and re.search(r"debit|withdraw|\bdr\b", low):
            found: dict[str, float] = {}                      # the column header: where credits and debits sit
            for x, s in ln:
                k = s.lower().strip(".():")
                side = ("cr" if re.match(r"credit|deposit", k) else "dr" if re.match(r"debit|withdraw", k) else None)
                if side and side not in found:
                    found[side] = x
            for x, s in ln:                                   # bare Cr / Dr headings only where no word names them
                k = s.lower().strip(".():")
                if k in ("cr", "dr") and k not in found:
                    found[k] = x
            cols.update(found)
            continue
        d, used = None, 0
        for skip in (0, 1) if len(words) > 1 and re.fullmatch(r"\d{1,5}\.?", words[0]) else (0,):
            for n in (1, 3, 2):                            # a serial-number column first is stepped over
                if len(words) >= skip + n:
                    d = parse_date(" ".join(words[skip:skip + n]))
                    if d:
                        used = skip + n
                        break
            if d:
                break
        amounts = []
        for i, (x, s) in enumerate(ln):
            if _AMOUNT.match(s):
                mark = re.search(r"(cr|dr)", s, re.I)
                nxt = ln[i + 1][1] if i + 1 < len(ln) else ""
                if not mark and _CRDR.match(nxt):
                    mark = _CRDR.match(nxt)
                v = abs(float(re.sub(r"[^\d.]", "", s)))
                amounts.append({"x": x, "v": v, "mark": (mark.group(1).lower() if mark else None),
                                "neg": s.startswith("-")})
        if not d or (re.search(r"opening|b/f|brought forward", low) and len(amounts) == 1):
            if opening is None and re.search(r"opening|b/f|brought forward", low) and amounts:
                b = amounts[-1]
                opening = -b["v"] if b["mark"] == "dr" or b["neg"] else b["v"]
            elif txns and not amounts and not re.search(r"page \d|statement|balance", low):
                txns[-1]["narration"] += " " + " ".join(words)          # a narration carried to the next line
            continue
        if len(amounts) < 2:
            continue
        bal = amounts[-1]
        balance = -bal["v"] if bal["mark"] == "dr" or bal["neg"] else bal["v"]
        moved = [a for a in amounts[:-1] if a["v"] > 0]
        if len(moved) != 1:
            continue
        a = moved[0]
        narration = " ".join(w for w in words[used:] if not _AMOUNT.match(w) and not _CRDR.match(w))
        txns.append({"date": d, "amount": a["v"], "x": a["x"], "mark": a["mark"], "balance": balance,
                     "narration": narration})
    if len(txns) >= 2 and txns[0]["date"] > txns[-1]["date"]:
        txns.reverse()                                           # newest first: read oldest first
    prev = opening
    for t in txns:
        side = None
        if prev is not None and abs(abs(t["balance"] - prev) - t["amount"]) < 0.015:
            side = "cr" if t["balance"] > prev else "dr"
        elif "cr" in cols and "dr" in cols:
            side = "cr" if abs(t["x"] - cols["cr"]) < abs(t["x"] - cols["dr"]) else "dr"
        elif t["mark"]:
            side = t["mark"]
        t["side"], prev = side, t["balance"]
    months: dict[tuple, dict] = {}
    for t in txns:
        if not t["side"]:
            continue
        k = (t["date"].year, t["date"].month)
        m = months.setdefault(k, {"credits": 0.0, "debits": 0.0, "not_sales": 0.0, "count": 0, "returns": 0,
                                  "closing": t["balance"], "first": t["date"], "last": t["date"]})
        narr = t["narration"].lower()
        if t["side"] == "cr":
            if _NOT_SALES.search(narr) or (own and all(w in narr for w in own)):
                m["not_sales"] += t["amount"]
            else:
                m["credits"] += t["amount"]
                m["count"] += 1
        else:
            m["debits"] += t["amount"]
        if _RETURNED.search(narr):
            m["returns"] += 1
        m["closing"], m["last"] = t["balance"], t["date"]
    period = re.search(r"(?:from|period)\D{0,20}?(\d{1,2}[/\-. ]\w{2,9}[/\-. ]\d{2,4})\s*(?:to|-)\s*:?\s*"
                       r"(\d{1,2}[/\-. ]\w{2,9}[/\-. ]\d{2,4})", flat, re.I)
    p_from, p_to = (parse_date(period.group(1)), parse_date(period.group(2))) if period else (None, None)
    whole = None if period else re.search(r"(?:from|period)\W{0,5}([A-Za-z]{3,9}[\s\-']+\d{2,4})\s*(?:to|-)\s*"
                                          r"([A-Za-z]{3,9}[\s\-']+\d{2,4})", flat, re.I)
    if whole and month_key(whole.group(1)) and month_key(whole.group(2)):     # "April 2024 to March 2025"
        a, b = month_key(whole.group(1)), month_key(whole.group(2))
        p_from, p_to = date(a[0], a[1], 1), date(b[0] + (b[1] == 12), b[1] % 12 + 1, 1) - timedelta(days=1)
    keys = sorted(months)
    if keys:                                                     # a part month at either end is not a month
        start = p_from or months[keys[0]]["first"]
        end = p_to or months[keys[-1]]["last"]
        if len(keys) > 1 and start.day > 7 and (start.year, start.month) == keys[0]:
            keys = keys[1:]
        if len(keys) > 1 and end.day < 24 and (end.year, end.month) == keys[-1]:
            keys = keys[:-1]
    out = []
    for k in keys:
        m = months[k]
        out.append({"month": month_label(k), "credits_cr": round(m["credits"] * factor, 4),
                    "debits_cr": round(m["debits"] * factor, 4), "closing_cr": round(m["closing"] * factor, 4),
                    "credit_count": m["count"], "returns": m["returns"],
                    "non_sales_credits_cr": round(m["not_sales"] * factor, 4)})
    return {"months": out, "transactions": len(txns), "unsided": sum(1 for t in txns if not t["side"]),
            "period": (f"{p_from:%d/%m/%Y} to {p_to:%d/%m/%Y}" if p_from and p_to else
                       f"{months[keys[0]]['first']:%d/%m/%Y} to {months[keys[-1]]['last']:%d/%m/%Y}" if keys else None)}


def _account_no(text: str) -> Optional[str]:
    m = re.search(r"(?:a/?c|account)\s*(?:no|number|#)\.?\s*[:\-]?\s*([A-Z0-9*][A-Z0-9*\-]{4,24}[0-9])\b", text, re.I)
    return re.sub(r"[\s\-]", "", m.group(1)).upper() if m and sum(c.isdigit() for c in m.group(1)) >= 6 else None


def _bank_name(text: str) -> Optional[str]:
    for ln in text[:4000].splitlines():
        m = re.search(r"\b((?:[A-Za-z&.]+\s){0,3}bank(?:\s+of\s+[A-Za-z]+)?)(?:\s+(?:ltd\.?|limited))?\b", ln, re.I)
        if m and not re.search(r"statement|account|branch|ifsc|address", m.group(1), re.I):
            return m.group(1).strip()
    return None


def _months_payload(months: list[dict]) -> dict:
    return {"months": months, "total_credits_cr": round(sum(m["credits_cr"] for m in months), 2),
            "total_debits_cr": round(sum(m["debits_cr"] for m in months), 2),
            "avg_balance_cr": round(sum(m["closing_cr"] for m in months) / len(months), 2) if months else None,
            "returns": sum(m.get("returns") or 0 for m in months)}


def llm_bank_summary(text: str, llm) -> list[dict]:
    """A statement summary in a layout the code does not know (a bank-statement analysis report, a bank's own
    monthly summary): the AI model reads its monthly totals. A long transaction list is not sent: sums are code's."""
    got = llm_fields(text, {"amount_unit": "rupees, lakh or crore, as the document states",
                            "monthly": "list of {month: 'Mon-YYYY', credits: number, debits: number, closing_balance: "
                                       "number}, one per month the document totals; [] when it only lists transactions"},
                     llm, "bank statement or bank-statement analysis report")
    unit = str(got.get("amount_unit") or "rupees").lower()
    factor = 1.0 if "cr" in unit else 0.01 if "lakh" in unit or "lac" in unit else 1e-7
    out = []
    for r in got.get("monthly") or []:
        k = month_key((r or {}).get("month"))
        try:
            if k and r.get("credits") is not None:
                out.append({"month": month_label(k), "credits_cr": round(float(r["credits"]) * factor, 4),
                            "debits_cr": round(float(r.get("debits") or 0) * factor, 4),
                            "closing_cr": round(float(r.get("closing_balance") or 0) * factor, 4),
                            "credit_count": 0, "returns": 0})
        except (TypeError, ValueError):
            continue
    return sorted(out, key=lambda m: month_key(m["month"]))


def _other_document(path: Path, text: str, source: str) -> bool:
    """True when the file is another kind of document: the classifier places it elsewhere, or nothing in its name or
    text looks like a statement (a sanction letter filed with them). A file with statement signs that still could
    not be read is reported; a scan without text is reported by the scanned-document check."""
    try:
        from src.flow.acquire.classify import classify, score
        got = classify(path.name, text)
        return (got is not None and got != source) or score(path.name, text).get(source, 0) == 0
    except Exception:
        return False


def read_bank_statement(path: Path, llm=None) -> dict:
    text = "\n".join(page_texts(path))
    tables = pdf_tables(path)
    f = form_fields(text)
    holder = _f(f, "account holder", "account name", "name of account holder", "customer name")
    months, method, period, note = [], "summary", _f(f, "statement period", "period"), None
    for r in table_rows(tables, ("month", "opening", "credits", "debits", "closing"), 7):
        months.append({"month": r[0], "opening_cr": to_num(r[1]), "credits_cr": to_num(r[2]),
                       "debits_cr": to_num(r[3]), "closing_cr": to_num(r[4]), "credit_count": int(to_num(r[5])),
                       "returns": int(to_num(r[6]))})
    if not months:
        tx = bank_transactions(path, holder)
        months, method, period = tx["months"], "transactions", period or tx["period"]
        if tx["unsided"] > max(3, tx["transactions"] * 0.1):
            note = f"{tx['unsided']} of {tx['transactions']} transactions could not be told credit or debit"
    # a sanction letter or facility note filed with the statements is not a statement: not read, not reported
    other = not months and _other_document(path, text, "bank_statements")
    if not months and llm is not None and not other:
        months, method = llm_bank_summary(text, llm), "ai"
    bank = _f(f, "bank") or _bank_name(text)
    payload = {"bank": bank, "account_type": _f(f, "account type"), "not_a_statement": other or None,
               "consolidated": bool(re.search(r"consolidated|all bank", f"{bank} {_f(f, 'account type')}", re.I)),
               "account_holder": holder, "account_no": _account_no(text), "period": period,
               **_months_payload(months), "limit_cr": _f(f, "sanctioned limit", "limit", num=True),
               "avg_utilisation_pct": _f(f, "average utilisation", num=True),
               "read_method": method if months else None, "read_note": note, "document": path.name}
    if method == "transactions" and months:
        payload["non_sales_credits_cr"] = round(sum(m.get("non_sales_credits_cr") or 0 for m in months), 2)
    return {"payload": payload, "identity": identity_in(text), "name_found": holder, "page": 1}


def combine_bank_statements(payloads: list[dict]) -> dict:
    """Statements of several accounts (or banks) as one: credits summed month by month, over the months every
    account covers. The same account uploaded twice is counted once."""
    accounts: dict[str, dict] = {}
    whole = [p for p in payloads if p.get("months") and p.get("consolidated")]
    used = [max(whole, key=lambda p: len(p["months"]))] if whole else payloads
    for p in used:
        if not p.get("months"):                 # a summary across all the banks already holds every account
            continue
        # the same account twice (a 6-month and a 12-month statement) is one account: by number, else bank and holder
        key = (p.get("account_no") or "|".join(str(p.get(k) or "").lower() for k in ("bank", "account_holder")).strip("|")
               or p.get("document") or str(len(accounts)))
        mine = accounts.setdefault(key, {})
        for m in p["months"]:
            k = month_key(m["month"])
            if k and (k not in mine or m.get("credit_count", 0) > mine[k].get("credit_count", 0)):
                mine[k] = m
    unread = [p.get("document") for p in payloads if not p.get("months") and p.get("document")
              and not p.get("not_a_statement")]
    if not accounts:
        base = dict(payloads[0]) if payloads else {}
        return {**base, **_months_payload([]), "unread": unread}
    common = set.intersection(*(set(a) for a in accounts.values()))
    if len(common) < 3:                                    # accounts over different periods: the longest one
        best = max(accounts.values(), key=len)
        accounts, common = {"best": best}, set(best)
    months = []
    for k in sorted(common):
        rows = [a[k] for a in accounts.values()]
        months.append({"month": month_label(k), "credits_cr": round(sum(r["credits_cr"] for r in rows), 4),
                       "debits_cr": round(sum(r["debits_cr"] for r in rows), 4),
                       "closing_cr": round(sum(r["closing_cr"] for r in rows), 4),
                       "credit_count": sum(r.get("credit_count") or 0 for r in rows),
                       "returns": sum(r.get("returns") or 0 for r in rows)})
    first = next(p for p in payloads if p.get("months"))
    banks = sorted({p.get("bank") for p in payloads if p.get("months") and p.get("bank")})
    ks = sorted(common)
    return {**first, **_months_payload(months), "accounts": len(accounts),
            "bank": first.get("bank") if len(banks) <= 1 else f"{len(banks)} banks ({', '.join(banks)})",
            "period": f"{month_label(ks[0])} to {month_label(ks[-1])}",
            "documents": [p.get("document") for p in used if p.get("months")],
            "unread": unread}


def _fy(k: tuple[int, int]) -> int:
    return k[0] + 1 if k[1] > 3 else k[0]


def _cells_after(flat: str, label: str, n: int, start: int = 0) -> Optional[list[float]]:
    """The first ``n`` numbers printed after ``label`` in a page flattened by joined() (wrapped label text skipped)."""
    m = re.compile(label, re.I).search(flat, start)
    if not m:
        return None
    out = []
    for cell in flat[m.end():].split("|")[1:30]:
        c = cell.strip()
        if re.fullmatch(r"-?[\d,]+(?:\.\d+)?|-", c):
            out.append(to_num(c))
            if len(out) == n:
                break
        elif out:
            break
    return out or None


_GST_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december")


def gstr3b_returns(text: str) -> list[dict]:
    """Form GSTR-3B as the GST portal prints it, one return per month (or quarter): the taxable value of outward
    supplies in table 3.1 — taxable (a), zero-rated (b), nil-rated and exempt (c) and non-GST (e), as aggregate
    turnover counts them — and the tax on them. Amounts are in rupees."""
    out = []
    parts = re.split(r"(?=Form\s*GSTR-?3B)", text, flags=re.I)
    for part in parts:
        if not re.search(r"3\.1", part) or not re.search(r"outward\s+taxable\s+supplies", part, re.I):
            continue
        flat = joined(part)
        y = re.search(r"(?:Year|Financial Year|F\.Y\.)\s*[|:\-]*\s*(20\d\d)\s*-\s*(\d{2,4})", flat, re.I)
        per = re.search(rf"(?:Period|Month|Tax period|Return period)\s*[|:\-]*\s*({_GST_MONTHS})"
                        rf"(?:\s*-\s*({_GST_MONTHS}))?", flat, re.I)
        if not (y and per):
            continue
        start = int(y.group(1))
        mons = [m.lower() for m in _GST_MONTHS.split("|")]
        m1 = mons.index(per.group(1).lower()) + 1
        m2 = mons.index(per.group(2).lower()) + 1 if per.group(2) else m1
        k1, k2 = (start if m1 > 3 else start + 1, m1), (start if m2 > 3 else start + 1, m2)
        a = _cells_after(flat, r"\(a\)\s*Outward\s+taxable\s+supplies", 5) or []
        b = _cells_after(flat, r"\(b\)\s*Outward\s+taxable\s+supplies\s*\(zero", 5) or []
        c = _cells_after(flat, r"\(c\)\s*Other\s+outward\s+supplies", 1) or []
        e = _cells_after(flat, r"\(e\)\s*Non-?\s*GST\s+outward", 1) or []
        if not a:
            continue
        taxable = sum(v[0] for v in (a, b, c, e) if v)
        tax = sum(a[1:5]) + (b[1] if len(b) > 1 else 0)
        filed = re.search(r"Date of (?:ARN|filing)\s*[|:\-]*\s*(\d{1,2}[/\-]\d{1,2}[/\-]\d{4})", flat, re.I)
        filed_on = parse_date(filed.group(1)) if filed else None
        due = date(k2[0] + (k2[1] == 12), k2[1] % 12 + 1, 24 if k1 != k2 else 20)
        out.append({"period": month_label(k2) if k1 == k2 else f"{month_label(k1)} to {month_label(k2)}",
                    "taxable_value_cr": round(taxable * 1e-7, 4),
                    "tax_paid_cr": round(tax * 1e-7, 4), "filed_on": f"{filed_on:%d/%m/%Y}" if filed_on else None,
                    "status": ("Filed on time" if filed_on and filed_on <= due else "Filed late" if filed_on
                               else "Filed")})
    return out


def return_months(r: dict) -> set:
    """The months a return covers: 'Apr-2025', or 'Apr-2025 to Jun-2025' for a quarterly return."""
    ends = [month_key(s) for s in str(r.get("period") or "").split(" to ")]
    if not ends or not all(ends):
        return set()
    a, b = ends[0], ends[-1]
    n = (b[0] * 12 + b[1]) - (a[0] * 12 + a[1])
    return {((a[0] * 12 + a[1] - 1 + i) // 12, (a[0] * 12 + a[1] - 1 + i) % 12 + 1) for i in range(n + 1)} \
        if 0 <= n < 12 else set()


def gst_turnover(returns: list[dict]) -> tuple[dict, dict]:
    """Aggregate turnover for each financial year the returns cover in full (12 months), and the months found in
    years they do not — a part year is not compared with a year's revenue."""
    by_fy: dict[int, dict] = {}
    for r in returns:
        covered = return_months(r)
        if not covered or r.get("taxable_value_cr") is None:
            continue
        fy = by_fy.setdefault(_fy(max(covered)), {"months": set(), "value": 0.0})
        if covered & fy["months"]:
            continue                                            # the same return twice
        fy["months"] |= covered
        fy["value"] += r["taxable_value_cr"] or 0
    full = {f"aggregate_turnover_fy{y}_cr": round(v["value"], 2) for y, v in by_fy.items() if len(v["months"]) >= 12}
    part = {f"fy{y}": len(v["months"]) for y, v in by_fy.items() if len(v["months"]) < 12}
    return full, part


def llm_gst(text: str, llm) -> dict:
    """GST documents in a layout the code does not know (GSTR-9, a CA's certificate, another portal print)."""
    got = llm_fields(text, {"gstin": "GSTIN", "legal_name": "legal name",
                            "financial_year": "the financial year, e.g. 2024-25",
                            "aggregate_turnover": "aggregate / total turnover for the year as printed (number)",
                            "amount_unit": "rupees, lakh or crore, as the document states",
                            "returns": "list of {period: 'Mon-YYYY', taxable_value: number, filed_on: 'dd/mm/yyyy'}"},
                     llm, "GST return or GST turnover document")
    unit = str(got.get("amount_unit") or "rupees").lower()
    factor = 1.0 if "cr" in unit else 0.01 if "lakh" in unit or "lac" in unit else 1e-7
    out = {"gstin": got.get("gstin"), "legal_name": got.get("legal_name"), "returns": []}
    fy = re.search(r"(20\d\d)\s*-\s*(\d{2,4})", str(got.get("financial_year") or ""))
    try:
        if fy and got.get("aggregate_turnover") is not None:
            out[f"aggregate_turnover_fy{int(fy.group(1)) + 1}_cr"] = round(float(got["aggregate_turnover"]) * factor, 2)
        for r in got.get("returns") or []:
            k = month_key((r or {}).get("period"))
            if k and r.get("taxable_value") is not None:
                out["returns"].append({"period": month_label(k), "taxable_value_cr": round(float(r["taxable_value"]) * factor, 4),
                                       "tax_paid_cr": None, "filed_on": r.get("filed_on"), "status": "Filed"})
    except (TypeError, ValueError):
        log.warning("AI reading of GST figures gave non-numbers")
    return out


def _gst_status(payload: dict) -> dict:
    returns = payload.get("returns") or []
    late = sum(1 for r in returns if str(r.get("status") or "").lower() == "filed late"
               or str(r.get("status") or "").lower() not in ("filed on time", "filed", "filed late"))
    return {"filing_status": ("Regular" if returns and not late else "Delayed" if returns
                              else payload.get("filing_status")),
            "filing_detail": f"{len(returns) - late} of {len(returns)} returns filed on time" if returns
            else payload.get("filing_detail"),
            "last_return_filed": f"GSTR-3B {returns[-1]['period']}" if returns else payload.get("last_return_filed"),
            "pending_returns": late}


def read_gst(path: Path, llm=None) -> dict:
    text = "\n".join(page_texts(path))
    tables = pdf_tables(path)
    f = form_fields(text)
    returns = [{"period": r[0], "taxable_value_cr": to_num(r[1]), "tax_paid_cr": to_num(r[2]), "filed_on": r[3],
                "status": r[4]} for r in table_rows(tables, ("return period", "taxable", "tax", "filed"), 5)]
    turnover, method = {}, "summary"
    for m in re.finditer(r"Aggregate turnover\s*(?:FY|F\.Y\.)\s*(20\d\d)-?(\d\d)\s*\(.*?\)\s*:\s*([\d,]+(?:\.\d+)?)",
                         text, re.I):
        turnover[f"aggregate_turnover_fy{2000 + int(m.group(2))}_cr"] = to_num(m.group(3))
    gstin, name = _f(f, "gstin"), _f(f, "legal name")
    if not returns and not turnover:
        returns, method = gstr3b_returns(text), "gstr3b"
        g = re.search(r"GSTIN(?:\s+of\s+the\s+supplier)?\s*[|:\-]*\s*(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])",
                      joined(text))
        n = re.search(r"Legal\s+name(?:\s+of\s+the\s+registered\s+person)?\s*[|:\-]*\s*([^|]{3,120})", joined(text), re.I)
        gstin, name = gstin or (g.group(1) if g else None), name or (n.group(1).strip() if n else None)
    other = not returns and not turnover and _other_document(path, text, "gst")
    if not returns and not turnover and llm is not None and not other:
        got, method = llm_gst(text, llm), "ai"
        returns = got.pop("returns")
        gstin, name = gstin or got.pop("gstin", None), name or got.pop("legal_name", None)
        turnover = {k: v for k, v in got.items() if k.startswith("aggregate_turnover_fy") and v}
    part = {}
    if method != "summary" and returns:
        full, part = gst_turnover(returns)
        turnover = {**full, **turnover}
    payload = {"gstin": gstin, "legal_name": name, "registration_status": _f(f, "status"),
               "registration_date": _f(f, "date of registration"), "nature_of_business": _f(f, "nature of business"),
               **turnover, "returns": returns, "turnover_part_year_months": part or None,
               "read_method": method if returns or turnover else None, "document": path.name,
               "not_a_statement": other or None,
               "filing_status": _f(f, "filing status"), "last_return_filed": _f(f, "last return")}
    payload.update(_gst_status(payload))
    return {"payload": payload, "identity": identity_in(text), "name_found": name, "page": 1}


def combine_gst(payloads: list[dict]) -> dict:
    """GST documents as one record: every return once (a month in two documents counted once), the turnover a
    document states, else the turnover of each full year the returns cover."""
    returns, seen, stated = [], set(), {}
    for p in payloads:
        stated.update({k: v for k, v in p.items() if k.startswith("aggregate_turnover_fy") and v
                       and k not in stated})
        for r in p.get("returns") or []:
            covered = return_months(r)
            if not covered or covered & seen or r.get("taxable_value_cr") is None:
                continue
            seen |= covered
            returns.append(r)
    returns.sort(key=lambda r: min(return_months(r)))
    full, part = gst_turnover(returns)
    base = next((p for p in payloads if p.get("gstin")), payloads[0] if payloads else {})
    out = {**base, **full, **stated, "returns": returns,
           "turnover_part_year_months": {k: v for k, v in part.items()
                                         if f"aggregate_turnover_{k}_cr" not in stated} or None,
           "documents": [p.get("document") for p in payloads if p.get("returns") or gst_complete(p)]}
    # a document that adds nothing (a GSTR-1 beside the GSTR-3B) is only worth a word when turnover is still missing
    out["unread"] = [] if gst_complete(out) else [p.get("document") for p in payloads if not p.get("returns")
                                                    and not gst_complete(p) and not p.get("not_a_statement")]
    out.update(_gst_status(out))
    return out


def gst_complete(payload: dict) -> bool:
    return any(k.startswith("aggregate_turnover_fy") and payload.get(k) for k in payload)


def _listed(v) -> Optional[bool]:
    """A list-search result as True (on the list), False (not on it) or None (not stated)."""
    t = str(v or "").strip().lower()
    if not t:
        return None
    if t.startswith(("no", "not ", "nil", "none", "clear", "negative", "false", "0")) or "no match" in t \
            or "not found" in t or "not listed" in t or "not reported" in t:
        return False
    if t.startswith(("yes", "listed", "match", "found", "flagged", "reported", "positive", "true")):
        return True
    return None


def read_registries(path: Path, llm=None) -> dict:
    """The regulatory-list search report the RM obtains while the CIC / RBI feeds are not connected: wilful
    defaulter (CIC), RBI defaulter list, RBI CFMC fraud registry, suit-filed accounts and NCLT cases."""
    text = "\n".join(page_texts(path))
    tables = pdf_tables(path)
    f = form_fields(text)
    payload = {"wilful_defaulter": _listed(_f(f, "wilful defaulter", "wilful-defaulter")),
               "rbi_defaulter_list": _listed(_f(f, "rbi defaulter", "defaulter list")),
               "fraud_flag": _listed(_f(f, "cfmc", "fraud registry", "fraud")),
               "search_date": _f(f, "search date", "report date", "date of search", "as of"),
               "company_name": _f(f, "company name", "borrower name", "entity name", "name")}
    suits = _f(f, "suit filed", "suits filed", "suit-filed", num=True)
    if suits is None and _listed(_f(f, "suit filed", "suits filed", "suit-filed")) is False:
        suits = 0.0
    if suits is not None:
        payload["suit_filed_amount_cr"] = float(suits)
    cases = [{"case": r[0], "forum": r[1], "status": r[2]}
             for r in table_rows(tables, ("case", "forum", "status"), 3)]
    nclt = _f(f, "nclt")
    if cases or _listed(nclt) is not None or nclt is not None:
        payload["nclt_cases"] = cases
    if all(payload.get(k) is None for k in ("wilful_defaulter", "rbi_defaulter_list", "fraud_flag")) and llm is not None:
        got = llm_fields(text, {"wilful_defaulter": "true if the company IS on the wilful-defaulter list, else false",
                                "rbi_defaulter_list": "true if the company IS on the RBI defaulter list, else false",
                                "fraud_flag": "true if the company IS reported to the RBI CFMC fraud registry, else false",
                                "suit_filed_amount_cr": "suit-filed amount in Rs crore (0 if none)"},
                         llm, "regulatory-list search report")
        for k in ("wilful_defaulter", "rbi_defaulter_list", "fraud_flag"):
            if isinstance(got.get(k), bool):
                payload[k] = got[k]
            elif got.get(k) is not None:
                payload[k] = _listed(got[k])
        if got.get("suit_filed_amount_cr") is not None and "suit_filed_amount_cr" not in payload:
            payload["suit_filed_amount_cr"] = to_num(str(got["suit_filed_amount_cr"]))
    found = [k for k in ("wilful_defaulter", "rbi_defaulter_list", "fraud_flag") if payload.get(k) is not None]
    if not found:
        # never read a document that states nothing as a clean result
        raise ValueError("no wilful-defaulter, RBI defaulter or CFMC fraud result found in the document")
    payload = {k: v for k, v in payload.items() if v is not None}
    return {"payload": payload, "identity": identity_in(text), "name_found": payload.get("company_name"), "page": 1}


READERS = {"mca": read_mca, "kyc": read_kyc, "bureau": read_bureau, "bank_statements": read_bank_statement,
           "gst": read_gst, "registries": read_registries}
# sources whose documents are read together: an account per statement, a month per GST return
COMBINE = {"bank_statements": combine_bank_statements, "gst": combine_gst}


def read_source_document(source_id: str, path: Path, llm=None) -> dict:
    """An uploaded document for one source → the source's envelope (as an API would return it)."""
    rtype = {"mca": ("mca", "company_master"), "kyc": ("ckyc", "kyc_record"), "bureau": ("bureau", "commercial_report"),
             "bank_statements": ("account_aggregator", "bank_statement"), "gst": ("gst", "turnover_summary"),
             "rating": ("rating", "rating_action"), "registries": ("registries", "regulatory_lists")}[source_id]
    r = read_rating(path) if source_id == "rating" else READERS[source_id](path, llm)
    key = r["identity"].get("cin") or r["identity"].get("pan") or path.stem
    env = envelope(rtype[0], rtype[1], key, r["payload"], provenance=_doc(path, r.get("page")))
    env["identity"], env["name_found"] = r["identity"], r.get("name_found")
    return env


def fy_of(d: date) -> int:
    return d.year + 1 if d.month > 3 else d.year
