"""Credit Copilot as a help guide: how to use the LOS, at every screen and stage.

    is_help_question  does a chat message ask how to use the app (rather than about the proposal's figures)?
    topics            the guide: hand-written topics for every screen and action, one topic per stage built from
                      config/flow.yaml (so a bank's own stages and button labels are used), and the glossary
                      read from docs/USER_GUIDE.md
    answer            with an LLM: the model answers from the guide and from where the user is (role, page,
                      proposal, what is blocking it); every figure it quotes is checked against what it was given.
                      Without an LLM (or when the answer is rejected): the best-matching topics, as written.

The guide never decides anything: it says where a button is and what it does. Figures about a proposal still come
only from the proposal's record (src/flow/copilot.py).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

GUIDE_PATH = Path(__file__).resolve().parents[2] / "docs" / "USER_GUIDE.md"

HELP_SYSTEM_PROMPT = """You are the Credit Copilot of a bank's loan origination system (LOS), acting as the help guide
for the officer described in "where_the_user_is". Answer how to use the LOS: which screen, tab, card, menu or button to
use, in what order, and what each stage, check and term means. Use ONLY the guide topics and the context given as JSON.
Rules: refer to buttons, tabs and menus by the exact names in the guide, in **bold**; when the user is stuck, use the
context's "blocking" list to say exactly what is holding the proposal and how to clear each item; when the proposal
is not with the user, say whose stage it is with; give short numbered steps when there is more than one step; do not
invent screens, buttons or features that are not in the guide; if the guide does not cover the question, say so and
suggest the nearest topic; do NOT calculate or estimate any number — quote figures exactly as they appear in the
context; never say the system approves or releases anything — named officers decide; be concise (at most 160 words).
Return ONLY a JSON object: {"answer": "<text>", "topics_used": ["<topic id>", ...]}"""

# a chat message that asks how to use the app, not what the proposal's figures are
_HELP = re.compile(
    r"\bhow (do|can|should|would|does) (i|we|you|one|this|the)\b|\bhow to\b|\bhow does\b|"
    r"\bwhere (is|are|do|can|does|will|should) (i|we|the|my|this)\b.*\b(button|tab|menu|report|pdf|cam|audit|letter|"
    r"download|upload|option|card|panel|page|screen|queue|pipeline|copilot|proposal)s?\b|"
    r"\bwhat does .+ mean\b|\bmeaning of\b|\bwhat is meant by\b|\bdefine\b|"
    r"\bwhy (can'?t|cannot|can’t|isn'?t|isn’t|is|am|won'?t|won’t)\b.*\b(submit|button|disabled|grey|greyed|blocked|"
    r"enabled|move|approve|sanction|recommend|stuck|release|send|proceed|forward|delete|edit)\w*|"
    r"\b(stuck|confused|lost)\b|\bhelp\b|\bguide\b|\btutorial\b|\bwalk me through\b|"
    r"\bwhat (is|are) (this|these) (screen|page|tab|button|card|panel|number|badge|colou?r)s?\b|"
    r"\bwhich (button|tab|menu|screen|page|role)\b|\bwhat happens (next|after|when|if)\b|"
    r"\bwho (does|approves|sanctions|is next|signs|releases|handles)\b|"
    r"\bcan i\b.*\b(delete|withdraw|archive|undo|edit|upload|download|return|skip|switch|restore|reopen|re-open)\b|"
    r"\b(workflow|procedure|process flow|how the app works|how this app works|use the app|use this app)\b|"
    r"\bwhat (can|should) i do (here|on this (page|screen))\b|\bwhat is my (job|role)\b|"
    r"\bswitch (role|user|workspace)\b|\bsign (out|in)\b|\blog ?(out|in)\b", re.I)

# a message saying the user cannot move the proposal on: answered from the live blockers first
_BLOCKED = re.compile(r"\bwhy (can'?t|cannot|can’t|isn'?t|isn’t|won'?t|won’t|is)\b|\bstuck\b|\bblocked\b|"
                      r"\bdisabled\b|\bgre[yа]ed\b|\bnot (enabled|working|moving)\b|\bwhat is (holding|blocking)\b",
                      re.I)

_STOP = {"what", "the", "is", "are", "was", "how", "for", "this", "does", "and", "which", "why", "can", "do", "i",
         "a", "an", "to", "of", "in", "on", "it", "my", "me", "we", "you", "there", "where", "when", "with", "be",
         "should", "would", "get", "use", "help", "please", "about", "from", "that", "at", "or", "if", "will",
         "any", "app", "screen", "page", "button", "want", "need", "tell", "explain", "show", "mean", "means"}


def is_help_question(text: str) -> bool:
    return bool(_HELP.search(text or ""))


# ── the guide ────────────────────────────────────────────────────────────────────────────────────────────────
# Each topic: id, title, keys (phrases that point to it), roles (None = everyone), page ('case' = on a proposal,
# 'list' = queue / pipeline / analytics, None = anywhere), text, and optionally goto (a section on the proposal page).

TOPICS: list[dict] = [
    {"id": "overview", "title": "What this app does", "keys": ["what is this app", "what does this app do",
     "how the app works", "workflow", "procedure", "overview", "los", "process", "get started", "start"],
     "text": "The LOS takes a corporate loan from the first request to the release of money. AI agents gather the "
             "borrower’s data, read the documents, do the arithmetic and draft the **CAM** (the credit report); "
             "named officers make every decision. A proposal moves through five stages: **Origination** (RM) → "
             "**Underwriting** → **Sanction** → **Credit Admin** (CAD) → **Disbursement**. Each officer works the "
             "proposals in **My Work Queue**, opens one, clears what the **What needs you** card lists, and moves it "
             "on with the button in the action bar at the bottom of the page."},
    {"id": "navigation", "title": "Finding your way around", "keys": ["menu", "sidebar", "left menu", "navigate",
     "navigation", "where is", "blue column", "left column", "find"],
     "text": "The blue menu on the left has **My Work Queue** (proposals waiting for you), **Deal Pipeline** (every "
             "proposal) and **TAT & Productivity** (turnaround and SLA analytics). When a proposal is open, the same "
             "menu shows **This proposal** with two groups you can expand or collapse: **Sections** (the same as the "
             "tabs: Overview, Borrower data, Risk & decision, Documents & CAM, Post-sanction, Activity) and **Reports & "
             "Governance** (Audit Trail Report, AI Governance Pack, Sanction Letter, Audit data, Withdraw, Archive, Delete). "
             "The yellow number on **Sections** counts the sections that have something for you; the number next to "
             "each section counts its open items. The search bar at the top finds a proposal by "
             "borrower, CIN or proposal ID; the bell lists what is assigned to you."},
    {"id": "signin", "title": "Signing in and switching role", "keys": ["sign in", "sign out", "log in", "log out",
     "login", "logout", "switch role", "switch user", "switch workspace", "change role", "another role",
     "other officer", "password"],
     "text": "Choose your workspace on the sign-in page (Origination, Credit Underwriting, Sanctioning Authority, "
             "Credit Administration or Disbursement Operations); the demo has no password. To act as another "
             "officer, click the **sign-out icon** at the top right, then choose the other workspace. Each officer "
             "sees every proposal but can act only on the ones at their own stage."},
    {"id": "queue", "title": "My Work Queue and Deal Pipeline", "keys": ["work queue", "my work queue", "queue",
     "deal pipeline", "pipeline", "all proposals", "filter", "show archived", "kpi", "tiles", "stage bar",
     "list of proposals"], "page": "list",
     "text": "**My Work Queue** lists the proposals waiting for you; **All Proposals** (or **Deal Pipeline**) lists "
             "every one. Filter by stage, by SLA status or by text, and tick **Show archived** to see archived ones. "
             "The tiles at the top summarise the pipeline (exposure, sanctioned, disbursed, SLA breaches, average "
             "TAT, auto-population). Click a stage in the stage bar to list only the proposals at that stage. Click a "
             "row to open the proposal."},
    {"id": "search", "title": "Searching for a proposal", "keys": ["search", "find a proposal", "find borrower",
     "look up", "cin", "proposal id"],
     "text": "Type at least two letters of the borrower’s name, its CIN or the proposal ID in the search bar at the "
             "top; pick a result to open it, or press **Enter** to filter the pipeline list."},
    {"id": "notifications", "title": "Notifications (the bell)", "keys": ["bell", "notification", "notifications",
     "alerts", "assigned to me", "red badge"],
     "text": "The bell at the top right shows how many proposals are with you and lists them, with how long each has "
             "been at your stage. The number next to **My Work Queue** in the left menu is the same count."},
    {"id": "initiate", "title": "Starting a new proposal (RM)", "keys": ["initiate", "new proposal",
     "start a proposal", "create a proposal", "create proposal", "open a proposal", "new loan", "new case",
     "add borrower", "new borrower", "prospect", "new-to-bank", "existing borrower"], "roles": ["rm"],
     "text": "Only the Relationship Manager starts proposals. 1. In **My Work Queue**, click **Initiate Proposal**. "
             "2. Choose **Existing borrower** (type part of the name or CIN in the search box and pick from the list; the sector list narrows it) or "
             "**New-to-bank prospect** (type the registered name; CIN and PAN are optional). 3. Enter the facility: "
             "product, amount (₹ Cr), tenor (months) and purpose. 4. Click **Initiate Proposal**. Nothing runs yet: "
             "open **Documents & CAM** and click **Generate CAM (AI)** or **Ingest Bank CAM**. A borrower that already "
             "has a proposal in progress is marked in the list; picking it opens that proposal instead."},
    {"id": "stages", "title": "The five stages and who does what", "keys": ["stages", "stage", "who does what",
     "roles", "role", "chain", "tracker", "next stage", "who approves", "who sanctions", "who releases",
     "what happens next", "after submit", "flow"],
     "text": "1. **Origination** (Relationship Manager) opens the proposal, gets the CAM written and fills what is "
             "missing, then **Submit for Underwriting**. 2. **Underwriting** (Credit Underwriter) answers the key risk "
             "challenges, records mitigants for deviations, may override figures with a rationale, then **Recommend "
             "for Sanction**. 3. **Sanction** (Sanctioning Authority) concurs with or returns each override, approves "
             "or rejects each deviation, then **Sanction**. 4. **Credit Admin** (CAD) collects and confirms the "
             "conditions precedent and prepares the disbursement request, then **Submit Disbursement Request**. 5. "
             "**Disbursement** runs the final compliance checklist and **Authorise Release**. Any stage after the "
             "first can return the proposal to the stage before it; some can decline. The tracker under the "
             "proposal’s header shows where it is and who holds it."},
    {"id": "case_page", "title": "The proposal page", "keys": ["proposal page", "case page", "tabs", "tab",
     "header", "layout", "this page", "this screen", "numbers on the tabs", "badge"], "page": "case",
     "text": "The header shows the borrower, the proposed limit, ratings, TAT, current stage and SLA, with the stage "
             "tracker below. The tabs split the work: **Overview** (what needs you, the engine’s verdict, mandatory "
             "checks), **Borrower data** (every credit data field and its source), **Risk & decision** (connections, "
             "auditor’s report, limit assessment, key risk challenges, deviations, overrides), **Documents & CAM** "
             "(the CAM and the data sources), **Post-sanction** (after sanction: conditions and disbursement) and "
             "**Activity** (the timeline). The same sections are listed under **This proposal → Sections** in the left menu. A "
             "number on a tab counts what is still open there for you. The action bar "
             "at the bottom holds the buttons that move the proposal on."},
    {"id": "todo", "title": "What needs you", "keys": ["what needs you", "to do", "todo", "pending for me",
     "my tasks", "open items", "what is left", "what's left"], "page": "case", "goto": "sec-todo",
     "text": "The **What needs you** card at the top of **Overview** lists everything you must still do on this "
             "proposal, each with a button that takes you straight to it (answer Copilot, go to a pending field, "
             "review checks, answer challenges, deviations, overrides, conditions). When it is empty and the main "
             "button in the action bar is enabled, nothing is blocking you."},
    {"id": "blocked", "title": "Why the main button is disabled", "keys": ["disabled", "greyed out", "can't submit",
     "cannot submit", "blocked", "stuck", "not enabled", "can't move", "cannot move", "can't approve",
     "can't sanction", "holding", "blocking"], "page": "case",
     "text": "The main button in the action bar (e.g. **Submit for Underwriting**, **Recommend for Sanction**, "
             "**Sanction**) stays disabled while something blocks the stage; each blocker is listed in red to the left "
             "of the buttons, and the **What needs you** card links to each one. Typical blockers: the CAM not "
             "generated or out of date (re-run it), mandatory fields pending (Borrower data → **Provide** or **Mark "
             "not provided**), deviations without a mitigant, overrides awaiting the Sanctioning Authority’s "
             "concurrence, open clarifications, conditions precedent not met, or no disbursement request. Buttons "
             "are also disabled while the CAM is being generated, and only the officer whose stage it is can act."},
    {"id": "generate_cam", "title": "Generating the CAM", "keys": ["generate cam", "generate the cam", "cam",
     "credit appraisal", "write the cam", "create cam", "run cam", "progress", "resume", "retry", "re-run",
     "rerun", "out of date", "stale"], "page": "case", "goto": "sec-cam",
     "text": "Open **Documents & CAM** and, on the Credit Appraisal Memorandum card, click **Generate CAM (AI)**. For "
             "a new-to-bank borrower the data agents gather the data first (step 1), then the engine analyses "
             "(step 2) and writes the CAM (step 3); a progress bar shows each step. If it stops, click **Resume**. "
             "When a figure changes, the CAM is marked out of date — click **Re-run CAM**; only the affected sections "
             "are rewritten. Download it with the **CAM** button in the proposal header."},
    {"id": "ingest_cam", "title": "Using the bank’s own CAM", "keys": ["ingest", "ingest bank cam", "upload cam",
     "bank cam", "existing cam", "own cam"], "page": "case", "goto": "sec-cam",
     "text": "On **Documents & CAM**, click **Ingest Bank CAM** and choose the bank’s CAM as a PDF. The CAM intake "
             "agent maps its sections, labels and figures with page references; the agents then fill what it does "
             "not state from the audited statements, and the engine builds the risk view."},
    {"id": "data_sources", "title": "Data sources and uploading documents", "keys": ["data sources",
     "upload", "document", "documents", "test pack", "load test pack", "agents", "api", "awaiting document",
     "missing documents", "bank statement", "gst", "bureau", "kyc", "annual report", "refresh", "re-run agents",
     "verification"], "page": "case", "goto": "sec-src",
     "text": "For a new-to-bank borrower, five agents (Identity & Registry, Financials, Credit & Banking, "
             "Compliance, Market & Reputation) fetch what online services provide. Where no service is connected, "
             "the **Data Sources** card on **Documents & CAM** lists the documents still needed: click **Upload** on "
             "a source to add its PDF, or, for UAT, **Load test pack**. Each source shows how it was obtained (via "
             "API or read from a document); click it to see the record. A failed cross-check needs **Explain this "
             "difference** or a replacement document. The CAM engine starts on its own once the minimum data is in."},
    {"id": "sources_pending", "title": "“Required data sources pending” (new-to-bank borrowers)", "keys": [
     "required data sources pending", "data sources pending", "data source pending", "source pending",
     "regulatory lists", "regulatory list", "wilful defaulter", "rbi defaulter", "cfmc", "nclt", "suits",
     "not found", "awaiting document", "missing source", "warning at the bottom", "red warning"],
     "roles": ["rm"], "page": "case", "goto": "sec-src",
     "text": "This blocker means a data source the bank requires for every proposal is not in yet — usually because "
             "its online service is not connected, so its document must be uploaded. It is not an error. To clear it: "
             "1. Open **Documents & CAM** → **Data Sources** and find the source marked **Awaiting document**, **Not "
             "found** or **Failed**. 2. Click **Upload** on it and choose the PDF — e.g. for **Regulatory lists** the "
             "search report from CIC (wilful defaulter), the RBI defaulter list, the RBI CFMC fraud registry and the "
             "suit-filed / NCLT searches. 3. The agent reads it in a few seconds; if the proposal’s figures change, "
             "click **Re-run CAM**. The blocker then disappears and **Submit for Underwriting** is enabled."},
    {"id": "fields", "title": "Borrower data fields", "keys": ["borrower data", "field", "fields", "provide",
     "mark not provided", "not provided", "missing field", "pending field", "go to field", "source of a figure",
     "provenance", "evidence", "where did this number come from", "edit a field", "override"],
     "text": "**Borrower data** lists every credit data field by section, each with its source (agent, document, "
             "bank CAM or a person). For a missing one click **Provide** and type the value, or **Mark not provided** "
             "if it is not available; **Go to field** jumps to the next pending one. Click a value to see its "
             "evidence and change history. At Underwriting the button is **Override**, and a rationale is mandatory "
             "(the Sanctioning Authority sees it). You can also type in Copilot, e.g. “change EBITDA to 35900 because "
             "the one-off gain is excluded”. The Copilot also asks for missing fields one at a time."},
    {"id": "copilot_answers", "title": "Answering Copilot’s questions", "keys": ["action required",
     "copilot is waiting", "answer copilot", "skip", "quick reply", "copilot question"],
     "text": "When Copilot needs something from you, the panel opens with an **Action required** box: type the "
             "answer and click **Send**, use a quick-reply button, upload a document where offered, or click **Skip — "
             "not provided**. A red dot on the **Copilot** button at the top right of the page shows it is waiting while the panel is closed."},
    {"id": "copilot", "title": "Using Credit Copilot", "keys": ["copilot", "chat", "assistant", "ai assistant",
     "close copilot", "open copilot", "collapse", "panel", "what can you do", "ask copilot"],
     "text": "Click the **Copilot** button at the top right of the page to open the panel; click it "
             "again or the **×** in the panel’s header to close it. On a proposal, Copilot answers from that proposal’s record (“What is still missing?”, "
             "“What should I do next?”, “Should the amount be reduced?”), records answers to its questions, and "
             "changes a figure when you type e.g. “change EBITDA to 35900 because …”. Anywhere in the app it also "
             "explains how to use the app: ask “How do I…”, “Why can’t I submit?” or “What does DSCR mean?”. It "
             "never approves or releases anything — you do."},
    {"id": "tour", "title": "The one-minute tour", "keys": ["tour", "walkthrough", "walk me through", "show me around",
     "new here", "first time", "where do i start", "getting started", "get started", "beginner", "onboarding"],
     "text": "Type **tour** here (or click **Take the one-minute tour** in the Copilot panel) and the app walks you "
             "through your screens, one part at a time, for your role. On a proposal, the RM also gets a **Get "
             "started** strip under the header: Add documents → Generate CAM → Fill missing fields → Submit — each step "
             "ticks itself as you work, and clicking a step takes you straight there."},
    {"id": "verdict", "title": "The engine’s verdict and key ratios", "keys": ["verdict", "approve refer decline",
     "refer", "recommendation", "risk strip", "key ratios", "credit quality", "score", "rating", "colour",
     "color", "green", "amber", "red"], "page": "case", "goto": "sec-todo",
     "text": "On **Overview**, the CAM engine verdict reads **Approve**, **Refer** or **Decline**, with the credit "
             "quality (internal rating and score) and the key ratios against policy. Colour shows policy status "
             "only: green within the limit, amber close, red outside. Going against an engine **Decline** needs a "
             "written justification, recorded as a deviation and shown to the next approver."},
    {"id": "checks", "title": "Mandatory checks", "keys": ["mandatory checks", "checks", "wilful defaulter",
     "record verification", "proceed with justification", "not verified", "demo data", "check open"],
     "page": "case", "goto": "sec-checks",
     "text": "The **Mandatory checks** card on **Overview** lists the checks the engine ran (wilful defaulter and RBI "
             "lists, bureau, MCA status, suits filed, KYC…). A check that could not be run shows **Not verified**, "
             "never a pass. For an open check click **Record verification** (say what evidence you saw) or **Proceed "
             "with justification** (say why the proposal can go on, and the mitigant)."},
    {"id": "challenges", "title": "Key risk challenges", "keys": ["challenge", "challenges", "key risk",
     "accept the risk", "justify", "ask the rm for evidence", "decline the proposal", "reduce the limit",
     "answer a challenge"], "page": "case", "goto": "sec-chal",
     "text": "On **Risk & decision**, each key risk challenge states the decision needed, what was found, why it "
             "matters and the evidence that would settle it. Answer it with one of its buttons: reduce the limit, "
             "correct a figure, **Accept the risk** with a written justification and mitigants, ask the RM for "
             "evidence (returns the proposal), or decline. Underwriting answers them before recommending; you can "
             "also ask Copilot “How do we answer: <challenge>?”."},
    {"id": "deviations", "title": "Deviation Register", "keys": ["deviation", "deviations", "mitigant",
     "policy breach", "deviation register", "approve deviation", "reject deviation", "hard rule"],
     "page": "case", "goto": "sec-dev",
     "text": "The **Deviation Register** on **Risk & decision** lists every policy breach. The RM or Underwriting "
             "records a **mitigant** (security, covenant, DSRA, equity, pricing) and a **justification** for each; "
             "the Sanctioning Authority then approves or rejects each. A failed **hard rule** (e.g. negative net "
             "worth, KYC) cannot be approved as a deviation — return the proposal for evidence, or decline it."},
    {"id": "overrides", "title": "Underwriting overrides and concurrence", "keys": ["overrides", "override",
     "concur", "concurrence", "return with remarks", "underwriting changed", "changes"], "page": "case",
     "goto": "sec-ovr",
     "text": "Every figure Underwriting overrides is listed under **Underwriting overrides** on **Risk & decision**, "
             "with the old and new value and the rationale. The Sanctioning Authority must **Concur** with each or "
             "**Return with remarks**; **Sanction** stays disabled until all are concurred. A returned override sends "
             "the proposal back to Underwriting."},
    {"id": "connections", "title": "Connections (knowledge graph)", "keys": ["connections", "knowledge graph",
     "graph", "connected", "group exposure", "related parties", "directors", "map", "exposure limit"],
     "page": "case",
     "text": "**Connections** on **Risk & decision** answers three questions — is anyone connected in financial "
             "stress, are we within our exposure limits, is the borrower linked to the bank’s own directors — then "
             "draws the map: directors and shareholders on the left, the borrower in the middle, lenders and group "
             "companies on the right. Red marks stress (e.g. SMA-2, NPA), amber a bank official, dashed lines demo "
             "data. The bars below show exposure to the borrower and its group against the limits."},
    {"id": "limit", "title": "Limit assessment and sustainable limit", "keys": ["limit assessment",
     "sustainable limit", "assessed limit", "mpbf", "operating cycle", "how much can we lend", "headroom",
     "reduce amount"], "page": "case", "goto": "sec-limit",
     "text": "**Limit assessment** on **Risk & decision** shows the working-capital need (operating cycle, turnover "
             "method or MPBF) and what is available for this proposal. The **sustainable limit** is the most the bank "
             "can lend before a policy ratio breaks. If the request does not fit, a challenge offers to set the limit "
             "(or extend the tenor); ask Copilot “Should the amount be reduced?” for the arithmetic."},
    {"id": "notes", "title": "Auditor’s report and notes to accounts", "keys": ["auditor", "audit opinion",
     "notes to accounts", "caro", "qualified opinion", "red flags"], "page": "case", "goto": "sec-notes",
     "text": "**Auditor’s report & notes to accounts** on **Risk & decision** shows the audit opinion and any red "
             "flags found in the auditor’s report and the CARO annexure, with the document they were read from."},
    {"id": "clarifications", "title": "Clarifications (asking an earlier stage)", "keys": ["clarification",
     "clarifications", "ask a question", "query", "ask the rm", "ask underwriting", "sla clock", "pause",
     "send answer", "withdraw question"], "page": "case", "goto": "sec-queries",
     "text": "To ask an earlier stage something without returning the proposal, use **Clarifications** on "
             "**Overview**: choose who to ask, type the question and click **Ask — keep the proposal here**. The "
             "proposal stays with you and its SLA clock pauses until they answer. The officer asked sees it in their "
             "**What needs you** card and answers with **Send answer**. You can **Withdraw question** while it is "
             "open; an open clarification blocks moving the proposal on."},
    {"id": "move_on", "title": "Submitting, recommending, returning or declining", "keys": ["submit",
     "recommend", "sanction", "return", "send back", "decline", "reject", "approve", "authorise release",
     "move forward", "move the proposal", "next stage", "remarks", "justification required"], "page": "case",
     "text": "Use the buttons in the action bar at the bottom of the proposal page. The main button moves the "
             "proposal on (**Submit for Underwriting**, **Recommend for Sanction**, **Sanction**, **Submit "
             "Disbursement Request**, **Authorise Release**); **Return to …** sends it to the previous stage and "
             "**Decline** closes it. Returning and declining need remarks; going against the engine’s verdict needs a "
             "written justification and mitigants. Everything is recorded in the audit trail and shown to the next "
             "officer."},
    {"id": "withdraw", "title": "Withdraw, archive or delete a proposal", "keys": ["withdraw", "archive",
     "restore", "delete", "remove", "cancel proposal", "close proposal", "housekeeping", "delete selected",
     "undo"],
     "text": "Open the proposal and use **This proposal → Reports & Governance** in the left menu: **Withdraw this proposal** closes it with "
             "a mandatory reason and keeps it for the record (the borrower can then have a new proposal); "
             "**Archive** hides a closed proposal from the pipeline (**Restore from archive** brings it back; tick "
             "**Show archived** on the list to see it); **Delete this proposal (demo)** removes it and its audit trail "
             "permanently. To delete several, the RM ticks them in **My Work Queue** and clicks **Delete selected**. "
             "Sanctioned and disbursed proposals cannot be deleted. Withdraw is also in the action bar."},
    {"id": "reports", "title": "Reports and downloads", "keys": ["report", "reports", "download", "pdf",
     "audit trail", "audit trail report", "ai governance", "governance pack", "sanction letter", "audit data",
     "json", "export", "print"],
     "text": "**CAM (PDF):** the **CAM** button in the proposal header. On the proposal, **This proposal → Reports & Governance** in "
             "the left menu has the **Audit Trail Report** (every decision and who made it, every field’s source, every "
             "change, the AI used), the **AI Governance Pack** (model card, AI use, fairness check), the **Sanction "
             "Letter** (after sanction) and **Audit data (JSON)**. **TAT & Productivity** in the left menu has the "
             "analytics."},
    {"id": "activity", "title": "Activity and audit trail", "keys": ["activity", "timeline", "history",
     "who did what", "log", "audit log", "events"], "page": "case",
     "text": "The **Activity** tab shows the proposal’s timeline: every action, decision, remark, change and agent "
             "run, with who and when. The full record is the **Audit Trail Report** under **This proposal → Reports "
             "& Governance** in the left menu."},
    {"id": "cad", "title": "Credit Admin: conditions precedent and the disbursement request", "keys": [
     "conditions precedent", "condition precedent", "conditions subsequent", "cp", "cad", "credit admin",
     "executed documents", "add demo executed documents", "confirm condition", "re-open", "disbursement request",
     "drawdown", "save request", "beneficiary account", "value date", "post-sanction"],
     "roles": ["cad", "disbursement_authoriser", "sanctioning_authority"], "page": "case", "goto": "sec-cp",
     "text": "After sanction, CAD works on the **Post-sanction** tab. 1. Under **Conditions Precedent**, upload each "
             "executed document (or, in the demo, **Add demo executed documents**); the agent checks each and marks "
             "what it can verify, and you **Confirm** the rest (**Re-open** undoes it). 2. Under **Disbursement "
             "Request**, enter the amount (within the sanctioned limit), beneficiary account and value date, then "
             "**Save request**. 3. Click **Submit Disbursement Request** in the action bar. Conditions subsequent "
             "are tracked after release."},
    {"id": "disbursement", "title": "Disbursement: releasing the loan", "keys": ["disbursement", "release",
     "authorise release", "pre-disbursement", "compliance checklist", "utr", "payment"],
     "roles": ["disbursement_authoriser", "cad"], "page": "case",
     "text": "Disbursement Operations opens the proposal’s **Post-sanction** tab, reviews the disbursement request "
             "and the **Pre-Disbursement Compliance Checklist**, then clicks **Authorise Release** (or returns it to "
             "CAD, or declines). In the demo no payment system is called; the release is recorded with a reference."},
    {"id": "sla", "title": "TAT, ageing and SLA", "keys": ["sla", "tat", "ageing", "aging", "turnaround",
     "time in stage", "breach", "approaching sla", "within sla", "clock"],
     "text": "Each stage has a target time (SLA). **Ageing · SLA** shows the time at the current stage against it: "
             "green within, amber approaching, red breached. **TAT so far** is the time since the proposal was "
             "opened. The clock pauses while a clarification you raised waits for an answer."},
    {"id": "analytics", "title": "TAT & Productivity analytics", "keys": ["tat & productivity", "analytics",
     "productivity", "dashboard", "where proposals wait", "quality of decisions", "statistics", "reporting"],
     "text": "**TAT & Productivity** in the left menu shows time to sanction and to release, where proposals wait, "
             "how much data the agents filled, decisions taken against the engine, SLA performance and recent "
             "activity, against the bank’s manual baseline."},
    {"id": "backtest", "title": "Back-test", "keys": ["back-test", "backtest", "past proposals"],
     "text": "When enabled, **Back-test** in the left menu runs the credit engine on past proposals and compares its "
             "verdict with what actually happened."},
    {"id": "limits_of_ai", "title": "What the system will not do", "keys": ["will not do", "can the ai approve",
     "does the ai decide", "invent", "trust", "accuracy", "hallucinate", "safe"],
     "text": "It never approves, sanctions, declines or releases money — a named officer does, with remarks. It never "
             "invents a number: figures come from documents, records or fixed calculations, each with its source. It "
             "never hides missing information: a check it could not run says **Not verified**."},
]

STAGE_HOWTO = {
    "rm": "1. Open **Documents & CAM** and click **Generate CAM (AI)** (or **Ingest Bank CAM**); for a new-to-bank "
          "borrower upload the documents the Data Sources card asks for. 2. Fill the pending fields on **Borrower "
          "data** (**Provide** or **Mark not provided**) — Copilot asks for them one at a time. 3. Clear open "
          "mandatory checks and record mitigants for any deviations. 4. Click **{approve}**.",
    "credit_risk": "1. Read the verdict and checks on **Overview**. 2. On **Risk & decision**, answer each key risk "
                   "challenge and record a mitigant and justification for each deviation. 3. Override any figure you "
                   "disagree with (**Override** on **Borrower data**, rationale mandatory) and **Re-run CAM** if asked. "
                   "4. Click **{approve}**, **{send_back}** or **{reject}**.",
    "sanction": "1. Review the verdict, challenges and answers. 2. Under **Underwriting overrides**, **Concur** or "
                "**Return with remarks** for each. 3. In the **Deviation Register**, approve or reject each "
                "deviation. 4. Click **{approve}**, **{send_back}** or **{reject}**.",
    "cad": "1. On **Post-sanction**, collect and verify each condition precedent (upload, or **Add demo executed "
           "documents**, then **Confirm** what the agent could not verify). 2. Fill and **Save request** under "
           "**Disbursement Request**. 3. Click **{approve}** (or **{send_back}**).",
    "disbursement": "1. On **Post-sanction**, check the disbursement request and the **Pre-Disbursement Compliance "
                    "Checklist**. 2. Click **{approve}**, **{send_back}** or **{reject}**.",
}


def stage_topics(stages: list[dict], role_labels: dict) -> list[dict]:
    """One topic per stage of config/flow.yaml: what the officer there does, with the stage's own button labels."""
    out = []
    for s in stages or []:
        labels = dict(s.get("labels") or {})
        labels.setdefault("approve", "Approve")
        labels.setdefault("send_back", "Return")
        labels.setdefault("reject", "Decline")
        how = STAGE_HOWTO.get(s["id"])
        if not how:
            continue
        who = role_labels.get(s["role"], s["role"])
        out.append({"id": f"stage_{s['id']}", "title": f"Working a proposal at {s['label']}",
                    "keys": [s["label"].lower(), (s.get("short") or "").lower(), who.lower(), "my stage",
                             "my job", "my role", "what do i do", "what should i do here", "what can i do here"],
                    "roles": [s["role"]], "page": "case",
                    "text": f"At **{s['label']}** the {who} works the proposal (target: {s.get('sla_hours', '—')} h). "
                            + how.format(**labels)})
    return out


@lru_cache(maxsize=1)
def glossary() -> list[dict]:
    """The glossary of docs/USER_GUIDE.md as topics, so the guide and the documentation never disagree."""
    try:
        text = GUIDE_PATH.read_text(encoding="utf-8")
    except OSError:
        return []
    part = text.split("## Glossary", 1)[-1] if "## Glossary" in text else ""
    out = []
    for m in re.finditer(r"^\|\s*\*\*(.+?)\*\*\s*\|\s*(.+?)\s*\|\s*$", part, re.M):
        term, meaning = m.group(1).strip(), m.group(2).strip()
        keys = [t.strip().lower() for t in re.split(r"\s*/\s*", term) if t.strip()]
        out.append({"id": "term_" + re.sub(r"[^a-z0-9]+", "_", term.lower()).strip("_"), "title": term,
                    "keys": keys, "term": True, "text": f"**{term}**: {meaning}."})
    return out


def topics(stages: Optional[list[dict]] = None, role_labels: Optional[dict] = None) -> list[dict]:
    return TOPICS + stage_topics(stages or [], role_labels or {}) + glossary()


# ── finding the right topics ─────────────────────────────────────────────────────────────────────────────────

def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9&’'-]*", (s or "").lower()) if w not in _STOP and len(w) > 1}


def search(question: str, all_topics: list[dict], role: str = "", page: str = "", limit: int = 3) -> list[dict]:
    q = " " + re.sub(r"\s+", " ", (question or "").lower()) + " "
    qw = _words(question)
    scored = []
    for t in all_topics:
        score = 0.0
        for k in t.get("keys") or []:
            if not k:
                continue
            if t.get("term"):
                # a glossary term must appear as a word (so "cp" does not match inside "copilot")
                if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", q):
                    score += 6 + len(k) / 10
            elif f" {k} " in q or (len(k) > 4 and k in q):
                score += 3 + len(k.split())
        score += 1.5 * len(qw & _words(t["title"]))
        score += 0.4 * len(qw & _words(t["text"]))
        if score <= 0:
            continue
        if t.get("roles") and role and role in t["roles"]:
            score += 1.5
        elif t.get("roles") and role and role not in t["roles"]:
            score -= 3
        if t.get("page") and page and t["page"] == page:
            score += 1
        scored.append((score, t))
    scored.sort(key=lambda x: -x[0])
    return [t for s, t in scored[:limit] if s >= 2]


# ── answering ────────────────────────────────────────────────────────────────────────────────────────────────

def _blocked_text(ctx: dict) -> Optional[str]:
    """Where the proposal is held, from the live state (not the guide)."""
    case = ctx.get("proposal")
    if not case:
        return None
    if case.get("status") != "open":
        return f"This proposal is closed ({case.get('status_label') or case.get('status')}); nothing can move it on."
    if not case.get("with_you"):
        return (f"This proposal is at **{case.get('stage')}**, with {case.get('held_by') or 'another officer'} — "
                f"only they can move it on. You can view it, and answer any clarification addressed to you.")
    lines = []
    if case.get("cam_running"):
        lines.append("The CAM is being generated — the buttons are enabled when it finishes.")
    for b in case.get("blocking") or []:
        lines.append(b)
    if case.get("needs_justification"):
        lines.append("Moving it on needs a written justification: " + "; ".join(case["needs_justification"]))
    if not lines:
        return (f"Nothing is blocking you: **{case.get('main_action') or 'the main button'}** in the action bar is "
                f"enabled.")
    return (f"**{case.get('main_action') or 'The main button'}** is held by:\n"
            + "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1))
            + "\n\nThe **What needs you** card on **Overview** has a button for each.")


def _offline(question: str, ctx: dict, found: list[dict]) -> dict:
    parts = []
    if ctx.get("proposal") and _BLOCKED.search(question or ""):
        # the live answer is the whole answer: what holds this proposal now, and where each item is cleared
        return {"answer": _blocked_text(ctx), "mode": "guide", "topics": ["blocked"]}
    if found:
        parts.append(found[0]["text"])
        rest = [t["title"] for t in found[1:] if found[0].get("term") or not t.get("term")]
        if rest:
            parts.append("Also see: " + "; ".join(rest) + ".")
    if not parts:
        return {"answer": "The help guide does not cover that yet. Try asking “How do I start a proposal?”, "
                          "“What do I do at my stage?”, “Why can’t I submit?” or “What does DSCR mean?”.",
                "mode": "guide", "topics": []}
    return {"answer": "\n\n".join(p for p in parts if p), "mode": "guide", "topics": [t["id"] for t in found]}


def answer(question: str, ctx: dict, all_topics: list[dict], llm=None) -> dict:
    """The help guide's answer: {answer, mode ('ai' | 'guide'), topics, goto?}."""
    question = (question or "").strip()
    role, page = ctx.get("role") or "", "case" if ctx.get("proposal") else "list"
    found = search(question, all_topics, role, page, limit=3)
    out = None
    if llm is not None and getattr(llm, "name", "") != "mock":
        out = _ai(question, ctx, all_topics, found, llm)
    if out is None:
        out = _offline(question, ctx, found)
        blocking = " ".join((ctx.get("proposal") or {}).get("blocking") or [])
        if out.get("topics") == ["blocked"] and "data sources pending" in blocking:
            # the blocker an RM cannot place: add how to clear it
            how = next((t for t in all_topics if t["id"] == "sources_pending"), None)
            if how:
                out["answer"] += "\n\n" + how["text"]
                out["goto"] = {"label": "Take me there", "target": "sec-src"}
                return out
    goto = next((t.get("goto") for t in found if t.get("goto")), None) if ctx.get("proposal") else None
    if goto:
        tab = {"sec-todo": "Overview", "sec-checks": "Overview", "sec-queries": "Overview", "sec-cam": "Documents & CAM",
               "sec-src": "Documents & CAM", "sec-chal": "Risk & decision", "sec-dev": "Risk & decision",
               "sec-ovr": "Risk & decision", "sec-limit": "Risk & decision", "sec-notes": "Risk & decision",
               "sec-cp": "Post-sanction"}.get(goto)
        if tab:
            out["goto"] = {"label": "Take me there", "target": goto}
    return out


def _ai(question: str, ctx: dict, all_topics: list[dict], found: list[dict], llm) -> Optional[dict]:
    from src.services.observation_narrator import _parse_json_object, unsupported_figures

    role, page = ctx.get("role") or "", "case" if ctx.get("proposal") else "list"
    wide = search(question, all_topics, role, page, limit=8)
    pick = {t["id"]: t for t in found + wide}
    for t in all_topics:                                  # the stage's own how-to is always relevant
        if t["id"].startswith("stage_") and role in (t.get("roles") or []):
            pick.setdefault(t["id"], t)
    guide = [{"id": t["id"], "title": t["title"], "text": t["text"]} for t in pick.values()]
    index = [t["title"] for t in all_topics if not t.get("term")]
    payload = {"where_the_user_is": ctx, "guide_topics": guide, "other_topics_available": index}
    content = json.dumps(payload, ensure_ascii=False, default=str)
    try:
        raw = llm.generate(prompt=f"Context and guide (JSON):\n{content}\n\nQuestion: {question}",
                           system_prompt=HELP_SYSTEM_PROMPT, temperature=0.1, max_tokens=700)
        try:
            data = _parse_json_object(raw)
        except Exception:
            plain = str(raw or "").strip()
            if not plain or plain.startswith(("{", "[")):
                raise
            data = {"answer": plain, "topics_used": []}
        text = str(data.get("answer") or "").strip()
        if not text:
            return None
        if unsupported_figures(text, content):
            return None                                   # never pass an unchecked figure through
    except Exception as e:                                # the guide's own text answers instead
        import logging
        logging.getLogger(__name__).warning("[COPILOT] help guide AI answer not used: %s: %s", type(e).__name__, e)
        return None
    return {"answer": text, "mode": "ai", "topics": [str(x) for x in data.get("topics_used") or []][:6]}


def suggestions(role: str, page: str) -> list[str]:
    """Starter questions for the help guide, by role and page."""
    if page == "case":
        return ["What do I do at my stage?", "Why can’t I submit?"]
    first = {"rm": "How do I start a new proposal?", "credit_risk": "What do I do as the underwriter?",
             "sanctioning_authority": "What do I check before sanctioning?",
             "cad": "How do I clear conditions precedent?",
             "disbursement_authoriser": "How do I release a loan?"}.get(role, "How does the app work?")
    return [first, "What happens at each stage?", "Where are the reports?"]


# ── "Ask Copilot" on a blocker in the action bar: what it is, why the bank requires it, how to clear it ────────

BLOCKERS = [
    # kind, how to recognise it (in the action bar's text), why it holds the stage, the guide topic, where to go
    ("sources", r"required data sources pending|documents? still needed",
     "The bank requires these sources for every new-to-bank borrower before the proposal can go to Underwriting; "
     "no online service is connected for them, so their documents must be uploaded.", "sources_pending", "sec-src"),
    ("verification", r"data verification failed",
     "Two sources disagree (for example the name or turnover in one document does not match another), so the data "
     "cannot be relied on until the difference is explained or the document replaced.", "data_sources", "sec-src"),
    ("cam_missing", r"generate or ingest the cam|cam has not been generated",
     "Every credit data field, ratio and check comes from the CAM; nothing can be reviewed or submitted without it.",
     "generate_cam", "sec-cam"),
    ("cam_running", r"cam generation in progress|cam is being generated",
     "The CAM is being written right now; the buttons are enabled as soon as it finishes — nothing for you to do.",
     "generate_cam", "sec-cam"),
    ("cam_stale", r"cam (is )?out of date",
     "A figure changed after the CAM was written, so the CAM no longer matches the data; the next officer must see "
     "a CAM that reflects the current figures.", "generate_cam", "sec-cam"),
    ("fields", r"mandatory fields?",
     "The bank’s policy requires these credit data fields on every proposal; each must be provided or marked not "
     "provided (with the reason) before the proposal moves on.", "fields", None),
    ("clarification", r"clarification",
     "You asked an earlier stage a question; the proposal waits here until they answer (your SLA clock is paused).",
     "clarifications", "sec-queries"),
    ("overrides", r"override",
     "Underwriting changed figures; the Sanctioning Authority must concur with each change (or return it) before "
     "sanction.", "overrides", "sec-ovr"),
    ("challenges", r"key risk challenge",
     "A high-severity risk was found; the bank needs a named officer’s decision on each — accept it with a "
     "justification, reduce the amount or decline — in the record before the proposal goes to sanction. Asking the RM "
     "for evidence is a step, not the decision.", "challenges", "sec-chal"),
    ("deviations", r"deviation|hard rule",
     "The proposal breaks a lending-policy rule; each breach needs a mitigant and justification (and the Sanctioning "
     "Authority’s approval). A hard rule cannot be approved at all.", "deviations", "sec-dev"),
    ("conditions", r"condition\(?s?\)? precedent",
     "Conditions precedent must be met (documents executed and verified) before any money can be released.",
     "cad", "sec-cp"),
    ("drawdown", r"disbursement request",
     "Disbursement Operations needs a saved disbursement request (amount within the sanctioned limit, account and "
     "value date) to release the loan.", "cad", "sec-dd"),
    ("release", r"compliance checks failing",
     "The pre-disbursement compliance checklist must pass before the loan is released.", "disbursement", "sec-dd"),
]


def blocker_kind(text: str) -> Optional[str]:
    t = (text or "").lower()
    return next((k for k, pat, *_ in BLOCKERS if re.search(pat, t)), None)


def explain_blocker(question: str, live: list[str], all_topics: list[dict]) -> dict:
    """The answer to "How do I clear this: <blocker>": the live blocker in full, why it holds the stage, and the steps
    to clear it, with a button to the place it is cleared. Fixed text: it is the same with or without an LLM."""
    asked = re.sub(r"^\s*how do i clear this\s*:\s*", "", question or "", flags=re.I).strip().rstrip("?")
    kind = blocker_kind(asked)
    if not kind:
        return {"answer": f"I could not match “{asked}” to anything holding this proposal. Ask “Why can’t I submit?” "
                          f"for the current list.", "topics": []}
    _, _, why, topic_id, target = next(b for b in BLOCKERS if b[0] == kind)
    full = next((b for b in live if blocker_kind(b) == kind), None)
    if full is None:
        return {"answer": f"“{asked}” is no longer holding this proposal — it has been cleared.", "topics": []}
    topic = next((t for t in all_topics if t["id"] == topic_id), None)
    detail = full.split(" — upload in")[0]
    parts = [f"**What is holding it:** {detail}", f"**Why:** {why}"]
    if topic:
        parts.append("**How to clear it:** " + topic["text"])
    out = {"answer": "\n\n".join(parts), "topics": [topic_id], "kind": kind}
    if target:
        out["goto"] = {"label": "Take me there", "target": target}
    elif kind == "fields":
        out["goto"] = {"label": "Take me there", "target": "missing"}
    return out
