# Agentic LOS: target architecture and MVP plan

Status: agreed direction, 2026-11-30. This document says what the product is, how it is put together on
Google Cloud, what the MVP contains, what is built but switched off, and what waits until we need to scale.
The developer guide ([DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md)) describes the code as it is today.

---

## 1. What we are building

A **general-purpose agentic loan origination system (LOS) on the Google stack** that a bank can plug into its
own ecosystem. Corporate credit first, with Indian credit norms as the default configuration.

The MVP is not a finished product, but **it must work end to end**: prospect, CAM, underwriting, sanction,
CAD, disbursement, with agents doing the work and people deciding.

### Principles

| Principle | What it means in practice |
|---|---|
| **Configuration, not code** | Stages, roles, products, data points, credit policy, approval authority, pricing, data sources and the CAM template are configuration. Onboarding a bank should not mean changing code. |
| **Built in, switched off** | SSO, paid data APIs and the bank's own systems (core banking, LMS, DMS) are built as adapters with a switch. They stay off in the MVP and are switched on when a client needs them. |
| **Agents propose, people decide** | Agents fill fields, gather data, write the CAM and suggest next steps. Every decision, and every action that changes a case, is taken or confirmed by the person whose role it is. |
| **Every figure has a source** | Each value shows where it came from (document page, API, engine, person). Agent replies may quote only figures that are on record; anything else is withheld. |
| **Demo data is labelled demo** | Stand-ins for paid or bank sources are allowed, and are always marked as demo, never as verified. |
| **Google stack, swappable model** | Gemini on Vertex AI by default; the model provider is configuration, so a bank can choose another. |

---

## 2. Reference architecture

The target follows Google's proposed pattern for agentic lending, made bank-neutral:

```
┌────────────────────────────────────────────────────────────────────────────────┐
│  EXPERIENCE                                                                    │
│  LOS web app (persona switcher; SSO built, off)  ·  Gemini Enterprise (agents) │
└───────────────┬────────────────────────────────────────────┬───────────────────┘
                │ REST (/api/flow)                           │ ADK (Agent Runtime)
                ▼                                            ▼
┌──────────────────────────────────┐          ┌─────────────────────────────────────┐
│  LOS CORE SERVICE (Cloud Run)    │◄────────►│  AGENT LAYER (Agent Runtime, ADK)   │
│  • case API, config-driven flow  │  LOS API │  • Credit Copilot                   │
│  • roles and stage gates         │          │  • Credit pipeline agent (India):   │
│  • field sources, audit, reports │          │    coordinator + sub-agents         │
│  • case store (SQLite + GCS now) │          │  • guardrails: figure check, judge  │
└───────────────┬──────────────────┘          └──────────────────┬──────────────────┘
                │                                                │ tools
                ▼                                                ▼
┌──────────────────────────────────┐          ┌─────────────────────────────────────┐
│  DATA                            │          │  CONNECTORS (adapters, switchable)  │
│  BigQuery credit mart + graph    │          │  MCA · bureau · GST · ratings ·     │
│  GCS documents and state copy    │          │  sanctions · news · core banking ·  │
│  (managed DB later)              │          │  LMS · DMS   (demo │ live │ off)    │
└──────────────────────────────────┘          └─────────────────────────────────────┘
```

**One rule keeps it pluggable and safe:** agents reach case data only through the LOS API, signed in as the
user's persona. The LOS enforces every role permission and stage gate. Agents never write to the case store
directly.

### Where things run, and why

| Part | Runs on | Why |
|---|---|---|
| LOS web app and core service | **Cloud Run** | A normal web service: scales to zero, cheap, simple to deploy. The bank can put its own front door in front of it. |
| Agents (copilot, credit pipeline) | **Agent Runtime** (Gemini Enterprise Agent Platform) | Managed sessions, scaling, tracing and evaluation for ADK agents; the native route into Gemini Enterprise. |
| Connectors | Inside the LOS service now; **MCP servers on Cloud Run** later | One contract per system type; a bank either points it at its system or brings its own server. |
| Data | BigQuery (mart, graph), GCS (documents, state copy) | Managed, Google-native. |

Today everything runs in one Cloud Run service because the agents were plain Python and SQLite needs a single
instance. The MVP moves the agents to Agent Runtime; the case store stays as it is until we scale (section 6).

---

## 3. The agents

### 3.1 Credit Copilot (built, ADK)

`credit-copilot/`, an agents-cli project with its own spec (`.agents-cli-spec.md`), lint, tests and eval.

- Answers questions from the case record only; figures checked against the record.
- Asks for missing fields with choices and records the answers.
- Proposes stage actions and withdrawal; acts only on the user's explicit "yes" in a later message, and only
  if the LOS still allows it.
- Surfaces: the LOS chat panel (switchable, falls back to the built-in copilot) and Gemini Enterprise.

### 3.2 Credit pipeline agent for India (to build)

Our own ADK agent, not a reuse of Google's Small Business Loans sample. That sample targets US small-business
form applications with US rules, mock data and a single "yes" approval, so it cannot be used directly. We use
the same standard ADK patterns (a coordinator running specialist sub-agents, typed outputs, a guard before each
step, a judge on the result) around **our existing agents**, which carry the Indian credit logic.

| Sub-agent | Built from (existing code) | Does |
|---|---|---|
| Document and CAM extraction | `src/flow/cam_intake.py`, `document_extractor.py`, `ingestion_agent.py` | Reads annual reports, CAMs, statements; fills data points with source and page |
| Data gathering (parallel) | `src/flow/acquire/` (identity, financials, credit, compliance, market) | Calls connectors (MCA, bureau, GST, ratings, sanctions, news) in parallel |
| Screening and policy | `screening_agent.py`, `src/engines/policy_engine.py`, `config/rules.yaml` | Hard rules, policy thresholds, mandatory checks |
| Analysis | financial analysis, validation, benchmark agents | Ratios, limit assessment (MPBF, turnover, operating cycle), data reliability |
| Investigation and challenge | `investigation_agent.py`, `challenge_agent.py` | Open questions with evidence; the case against |
| **Pricing (new, simple)** | new, `config/pricing.yaml` | Rate from the rating via the rate card (section 4.4) |
| CAM writing | `narrative_agent.py`, `cam_llm_renderer.py` | The CAM, section by section, figures checked |

The coordinator replaces today's pipeline runner (`src/agents/pipeline.py`). The approval chain stays in the LOS
(RM → underwriter → sanctioning authority → CAD → disbursement); the agent prepares, people approve.

Migration is one sub-agent at a time, behind the current interfaces, each checked against the existing CAM
snapshot tests and its own eval cases before it replaces the old code.

**Every agent under ADK (decided and built 2026-11-30).** One ADK graph workflow, the credit-pipeline agent on
Agent Runtime, runs the whole CAM run: the eight pipeline steps, then the seven case-analysis steps. Each agent
takes one of two forms:

| Form | For | Agents |
|---|---|---|
| **LLM agent**: the pipeline's writer (`credit-pipeline/app/writer.py`), an ADK `LlmAgent` on Gemini with the task's skill | judgement and writing | notes reader (skill `notes-reading`), CAM writing (skill `cam-writing`) |
| **Code node**: a function node in the workflow; the rules and arithmetic run unchanged in the LOS, no model call | anything that must give the same answer every time | ingestion, PEP screening, financial analysis, validation, benchmark, policy; then observations, investigation, challenge, repayment, stress test, reassessment, banker CAM |

```
data_ingestion ─┬─ financial_analysis ── benchmark ─┐
                ├─ validation ──────────────────────┴─ policy ─┐
                └─ notes_reader* ──────────────────────────────┤
pep_screening ─────────────────────────────────────────────────┴─ narrative* ─┐
  ┌─ observations ─┬─ investigation ── challenge ─┐                          │
  │                └─ repayment ──────────────────┤                          │
  └─ stress_test ─────────────────────────────────┴─ reassessment ── final_cam
                                                  (* model work by the writer)
```

How the model work moves without losing the checks: the LOS keeps building each prompt from verified data and
checking every figure in the answer (with one corrective rewrite), and keeps section checkpoints and parallel
sections. Only the model call goes to the writer (`src/application/agent_writer.py`). If the writer cannot
answer, that call goes to the LOS's own model, so a CAM never fails because of the agent.

Calculations stay deterministic. An LLM is never asked to compute a ratio or apply a policy threshold; it
reads the computed figures and writes about them. Investigation, challenge and reassessment are rules-based
today, so they are code nodes; if one later needs judgement (for example, wording a challenge), it gets an LLM
agent with a skill the same way.

The rest of the model work in the LOS (the copilot's fallback, document intake, the analyst chat) stays on the
LOS's own model for now: those run outside a CAM run, where a sleeping agent would add a cold start.

Checked: for all 21 seeded borrowers the agent-driven run gives the same pipeline results and the same case
record as the built-in path, and is not slower (`tests/test_pipeline_agent_e2e.py`).

Where the data lives does not change: the agents read and write case data only through the LOS API (section 2),
so moving an agent never moves the database.

### 3.4 Skills (Agent Skills standard)

The agents load bank know-how as **skills**, in the open Agent Skills format (agentskills.io): one folder per
skill with a `SKILL.md` and optional `references/`, `assets/` and `scripts/`. ADK loads them
(`google.adk.skills.load_skill_from_dir`; also from a Cloud Storage bucket).

Built: `cam-writing` and `notes-reading` in `credit-pipeline/app/skills/`. The writer is given its task's skill
with each request rather than looking it up with a tool, because a lookup would add a model turn to every CAM
section. Each skill has a version (a hash of its text); cached CAM sections are keyed by it, so editing a skill
rewrites the sections it shapes on the next run. For an agent with many skills and open-ended tasks (the
copilot), ADK's `SkillToolset` gives the agent only each skill's name and description and loads the full text
when needed.

| Skill | Used by | Holds |
|---|---|---|
| `credit-policy` | copilot, investigation, challenge | the bank's policy notes and RBI norms, in plain words, with where each applies |
| `cam-writing` (built) | CAM writing | section guidance and house style; later the bank's CAM template (`assets/`) |
| `notes-reading` (built) | notes reader | what to look for in the notes to accounts and the auditor's report |
| `sector-<name>` (infrastructure, NBFC, MSME, …) | CAM writing, challenge | what to look at for that sector, typical risks and benchmarks |
| `pricing-deviations` | copilot, pricing | how to explain a rate and when a quote needs a deviation |
| `los-how-to` | copilot | how the LOS works for each role (stages, what each button does) |

A bank pack (section 4.1) includes a skills bucket. A new bank's rules mean new or edited skill folders, not
code changes.

**Optional, later:** a market-research sub-agent (pattern from Google's Financial Advisor sample, Google Search
grounding with citations) for the CAM's industry outlook, alongside the news screening.

### 3.3 Guardrails, for every agent

- **Figure check** (deterministic): a reply quoting a number not in the record is withheld.
- **No raw codes**: rule codes are shown as words.
- **Role and stage gates**: enforced by the LOS API, re-checked before any action.
- **Judge** (LLM-as-judge on eval, optionally on replies): grounding and step order.
- **Later:** Model Armor and Agent Gateway in front of the agents.

---

## 4. Plug-and-play: what a bank configures

### 4.1 The bank pack (configuration files)

| File | What the bank sets |
|---|---|
| `config/flow.yaml` | Stages, roles, users, data points, answer options, conditions |
| `config/rules.yaml` | Hard rules and credit policy thresholds |
| `config/approval.yaml` | Approval authority and deviation escalation |
| `config/exposure.yaml` | Exposure limits (Tier 1 capital, single and group borrower) |
| `config/sector_profiles.yaml`, `benchmarks.yaml` | Sector norms and benchmarks |
| `config/data_sources.yaml`, `external_apis.yaml` | Which sources are used, and each one demo / live / off |
| `config/llm_providers.yaml` | Model and provider |
| `config/pricing.yaml` (new) | Rate card (section 4.4) |
| CAM template (to make configurable) | Sections and their order; today fixed in the renderer |

Later, these are packaged and versioned as one bank pack per client.

### 4.2 Connectors: one contract, three modes

Every data source returns the same envelope (source, status, payload, provenance), so switching a source from
demo to live changes configuration, not code.

| Mode | Meaning |
|---|---|
| `demo` | Labelled stand-in data (today: bureau, MCA, registries, bank records) |
| `live` | The real API (today live: GLEIF, sanctions lists, GDELT news, public filings) |
| `off` | Not used; the case shows the source as not connected |

### 4.3 Identity

MVP: the persona switcher (no sign-in), as today. Built and switched off: an identity adapter that maps the
bank's own user groups to LOS roles through standard OpenID Connect, enabled per client.

### 4.4 Risk-based pricing (simple version, MVP)

- **Rate card** in `config/pricing.yaml`: a benchmark (MCLR, repo or T-bill) plus a spread per internal rating
  grade, with small adjustments for tenor, security and product.
- **The pricing agent proposes** the rate from the case's rating, with its reason, e.g. "MCLR + 1.00%: rating B,
  24-month working capital, first charge on current assets". The pricing field is filled by the agent, not typed.
- **Below the card** = a pricing deviation in the Deviation Register, approved by the right authority, as with
  policy deviations today.
- RAROC (return against capital at risk) comes later.

### 4.5 Oversight and analytics: Looker on the credit mart (optional, MVP)

The LOS already refreshes a credit data mart in BigQuery every minute (proposals, data points, checks,
challenges, deviations, events, and the knowledge graph's nodes and edges; `src/core/mart.py`). Looker puts it
in front of management and risk without new LOS screens:

| Audience | Views |
|---|---|
| Credit heads, management | Pipeline by stage, turnaround and SLA breaches by role, approval / decline / referral rates, amounts sanctioned |
| Risk | Deviations by type and authority, failed hard rules, early-warning flags, sector and group exposure (graph) |
| Agentic business case | Fields filled by agents vs people, time saved per CAM, overrides of agent values, AI usage by step |
| Data quality | Sources demo / live / missing; conflicting figures between sources |

- **MVP:** a few BigQuery views over the mart plus one **Looker Studio** report (free, direct BigQuery
  connection), linked from the LOS reports page.
- **Client:** **Looker** (semantic model, governance, embedding) when the bank has or wants it; the bank's MIS
  team can build its own views on the mart without touching LOS code.
- **Later:** Looker's Gemini conversational analytics for portfolio questions in plain words, alongside the
  copilot's per-case answers (subject to the project's licences).

---

## 5. Built in, switched off until a client needs it

| Capability | MVP state | Switched on by |
|---|---|---|
| SSO (OpenID Connect) | Adapter built, off; persona switcher used | identity configuration |
| Paid data: bureau (CIBIL / CRIF), MCA, GST, ratings, Probe42 | Connector seam and demo stand-ins; live off | `data_sources.yaml` per source |
| Bank systems: core banking, LMS, DMS (read and push back) | Connector seam; off | connector configuration |
| Gemini Enterprise publishing | Copilot ready to publish | a Gemini app in the client's project |

"Built" means the adapter interface, the configuration switch and a stand-in exist, so turning one on is
integration work against the client's system, not new product code.

---

## 6. Later: when we scale

Not needed for the MVP, which runs as a single instance. Needed when several copies must run at once (many
users, high availability):

| Item | Why it waits |
|---|---|
| Managed case store (Firestore or Cloud SQL) instead of SQLite + GCS copies | Cases already pause and resume, and the LOS already blocks steps that are not ready; only multi-instance needs this. Agents use the LOS API, so the change stays inside the LOS. |
| Job queue (Pub/Sub or Cloud Tasks) for CAM generation | Background threads are enough on one instance |
| Model Armor and Agent Gateway | Our own guardrails cover the MVP |
| AG-UI streaming between the web app and agents | REST is enough for the MVP |
| RAG Engine / Memory Bank for policy documents and norms | Policy and norms are configuration today |
| React frontend | Changes the look, not the architecture |
| RAROC pricing, packaged bank packs, CI/CD | After the simple versions prove out |

---

## 7. MVP plan

In this order (agreed 2026-11-30). Each step gets its own short spec, is built on a branch, and is checked before
the next starts.

| # | Step | Done when |
|---|---|---|
| 1 | **Credit pipeline agent**: coordinator plus sub-agents, migrated one at a time (section 3.2) | A CAM generated through the ADK pipeline matches today's CAM checks and snapshot tests. **Slice 1 built 2026-11-30** (`credit-pipeline/`): identical output, equal speed. **All agents under ADK 2026-11-30**: 15 workflow nodes; notes reader and CAM writing by the writer with skills (section 3.2) |
| 2 | **Deploy the copilot** to Agent Runtime and **publish** it to Gemini Enterprise (each with approval) | A user picks a persona and works a case from Gemini Enterprise |
| 3 | **Copilot in the LOS panel**: the panel relays to the ADK agent (`COPILOT_BACKEND=adk`), falls back to the built-in copilot | The same copilot answers in the panel and in `agents-cli run`; actions confirm in the panel |
| 4 | **Simple risk-based pricing** (section 4.4) | Pricing is proposed from the rating; a below-card quote raises a deviation |
| 5 | **Switch seams**: connector modes (demo / live / off) for every source, SSO adapter off, bank-system connectors off | Each can be flipped in config; nothing breaks when it is off |
| 6 | **Configurable CAM template** | A bank can reorder or rename CAM sections in config |
| 7 | **Looker dashboards (optional)**: BigQuery views over the credit mart and a Looker Studio report linked from the LOS reports page (section 4.5) | Pipeline, turnaround, deviations, exposure and agent-vs-person fill rates visible in Looker Studio, refreshed from the live mart |

Throughout: lint, unit tests and eval for agents (agents-cli); targeted LOS tests for each change; the full test
suite before each deploy.

---

## 8. Decisions

| Date | Decision |
|---|---|
| 2026-11-30 | Product is a bank-agnostic agentic LOS on the Google stack; MVP must work end to end |
| 2026-11-30 | SSO, paid APIs and bank systems are built in and switched off until a client needs them |
| 2026-11-30 | Agents on Agent Runtime (ADK); LOS core on Cloud Run; agents use only the LOS API |
| 2026-11-30 | Google's Small Business Loans sample is not used directly (US rules, mock data, single approval); we build our own India credit agent from our existing agents, using the same ADK patterns |
| 2026-11-30 | Google's Financial Advisor sample: only its market-research pattern, optional, later |
| 2026-11-30 | Managed case store and step guard on a workflow database wait until we scale |
| 2026-11-30 | Simple risk-based pricing (rate card plus deviation) is in the MVP; RAROC later |
| 2026-11-30 | Copilot actions confirm in two turns, enforced in code (works in any chat client) |
| 2026-11-30 | Looker on the BigQuery credit mart is an optional MVP item: Looker Studio first, full Looker when a client needs it |
| 2026-11-30 | Every agent under ADK: judgement and writing by the writer LlmAgent with skills, calculations and rules as code nodes in the ADK workflow (never computed by an LLM); the LOS keeps prompts, figure checks and checkpoints |
| 2026-11-30 | Bank know-how ships as Agent Skills (agentskills.io format), loaded by ADK from a skills bucket in the bank pack |
