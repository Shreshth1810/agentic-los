"""Data ingestion: DMS fetch, document extraction, authenticity checks, ETB analytics, cached public records."""

import logging

from src.agents.base_agent import BaseAgent
from src.agents.financial_overrides import apply_uploaded_financial_overrides
from src.core.config_manager import config
from src.core.runtime_paths import DOCUMENTS_ROOT
from src.data import demo_registry

log = logging.getLogger(__name__)


class DataIngestionAgent(BaseAgent):
    name = "data_ingestion"
    description = "Fetch docs from DMS, OCR extract, verify authenticity, fetch APIs"

    def run(self, context):
        cd = context["company_data"]
        entity_id = cd["borrower"].entity_id
        stores = context.get("_stores", {})
        extraction_store = stores.get("extraction", {})
        etb_store = stores.get("etb", {})
        progress = self.emitter(context)

        def emit(msg):
            log.debug("[DIA] %s", msg)
            progress(msg)

        on_progress = context.get("_on_progress")
        if on_progress:
            # which document is being read, for the progress bar ("Reading documents · 2 of 4 · …")
            emit.on_document = lambda done, total, name, cached: on_progress(
                {"type": "doc_progress", "agent": self.name, "done": done, "total": total, "name": name,
                 "cached": cached})

        cached_extraction = "extraction_engine" in (extraction_store.get(entity_id) or {})
        dms = self._fetch_from_dms(entity_id, cd, emit) or {}
        downloaded_reports: dict = {}          # the reference-CAM folder path was removed in round 8 (it did not exist)
        self._extract_documents(entity_id, cd, extraction_store, downloaded_reports, emit)
        if not cd.get("financials"):
            # Every engine after this point analyses financial statements; without one (e.g. a new
            # prospect whose audited statements were not uploaded) stop with what is needed.
            raise RuntimeError(f"No financial statements for {entity_id}: none on record and none could be read "
                               "from the uploaded documents — upload the audited financial statements "
                               "(financials/audited_financials_fy<year>.pdf)")
        self._verify_authenticity(entity_id, cd, emit)
        cd["document_inventory"] = self._document_inventory(entity_id, cd)
        self._run_etb_analytics(entity_id, cd, extraction_store, etb_store, emit)

        emit("Web-crawl enrichment skipped — only verified public records and uploaded documents are used.")
        emit("Social-media screening skipped — only verified data sources are used.")
        external = self._external_data(cd, emit)
        self._statements_from_documents(entity_id, cd, emit)
        self.diagnostics = {
            "execution_mode": "io+cached" if cached_extraction or dms.get("cache_hit") else "io",
            "documents": dms.get("total_documents", 0), "dms_cache_hit": bool(dms.get("cache_hit")),
            "extraction_source": "memory cache" if cached_extraction else "documents (per-file OCR cache)",
            "external_sources": sorted(k for k, v in external.items() if v),
        }
        log.debug("DataIngestionAgent complete for %s", entity_id)
        return {
            **external,
            "web_crawl_news": {"articles": [], "sentiment_summary": {}, "crawl_date": ""},
            "swot_signals": {},
            "social_media": {},
            "downloaded_reports": downloaded_reports,
        }

    # ── Steps ────────────────────────────────────────────────────────────

    @staticmethod
    def _fetch_from_dms(entity_id, cd, emit):
        from src.services.dms_service import dms_service
        emit("Fetching documents from DMS (Document Management System)...")
        result = dms_service.fetch_documents(entity_id, company_data=cd, on_progress=emit)
        log.debug("DIA dms: %d documents, categories=%s", result.get("total_documents", 0),
                  [c["category"] for c in result.get("categories_populated", [])])
        return result

    @staticmethod
    def _extract_documents(entity_id, cd, extraction_store, downloaded_reports, emit):
        from src.services.document_extractor import extract_all_documents

        cached = extraction_store.get(entity_id)
        # Re-extract when the cache predates newer keys such as extraction_engine.
        stale = cached is None or "extraction_engine" not in cached
        if stale and (DOCUMENTS_ROOT / entity_id).exists():
            try:
                emit("Extracting documents (PyMuPDF OCR engine)...")
                extraction_store[entity_id] = extract_all_documents(entity_id, DOCUMENTS_ROOT,
                                                                    on_document=getattr(emit, "on_document", None))
            except Exception as e:
                emit(f"Skipping OCR extraction: {e}")
                extraction_store.setdefault(entity_id, {"document_count": 0, "documents": [], "warning": str(e)})

        ext_data = extraction_store.get(entity_id, {})
        reports_for_entity = downloaded_reports.get("entity_extractions", {}).get(entity_id)
        if reports_for_entity:
            ext_data["downloaded_annual_reports"] = reports_for_entity
        cd["extraction"] = ext_data
        apply_uploaded_financial_overrides(cd, ext_data, emit=emit)

    @staticmethod
    def _verify_authenticity(entity_id, cd, emit):
        try:
            from src.engines.document_ocr_engine import verify_batch
            entity_dir = DOCUMENTS_ROOT / entity_id
            if not entity_dir.exists():
                return
            pdfs = list(entity_dir.rglob("*.pdf"))
            if not pdfs:
                return
            emit(f"Verifying document authenticity ({len(pdfs)} files, SHA-256)...")
            known = (cd.get("extraction") or {}).get("document_verification") or {}
            names = [p.name for p in pdfs]
            if (len(set(names)) == len(names)
                    and all("file_size_bytes" in (known.get(name) or {}) for name in names)):
                # Extraction already fingerprinted every PDF (cached by content); reuse it
                # instead of hashing and opening each file a second time.
                entries = [known[name] for name in names]
                cd["document_verification"] = {
                    "verified_count": sum(1 for e in entries if e.get("is_verified")),
                    "total_documents": len(entries),
                    "total_size_mb": round(sum(e["file_size_bytes"] for e in entries) / (1024 * 1024), 2),
                }
                return
            verification = verify_batch(pdfs)
            cd["document_verification"] = {
                "verified_count": verification["verified_count"],
                "total_documents": verification["total_documents"],
                "total_size_mb": verification["total_size_mb"],
            }
        except Exception as e:
            log.warning("Doc verification error: %s", e)

    @staticmethod
    def _document_inventory(entity_id, cd) -> dict:
        """Which checklist documents exist for the borrower (validation's NTB checklist reads this)."""
        entity_dir = DOCUMENTS_ROOT / entity_id
        files = ([p for p in entity_dir.rglob("*") if p.is_file() and p.name != "metadata.json"]
                 if entity_dir.exists() else [])
        names = [p.name.lower() for p in files]

        def in_dir(folder):
            return [p.name for p in files if p.parent.name == folder]

        kyc = [n for n in in_dir("kyc") if "board_resolution" not in n.lower()]
        inventory = {
            "has_kyc": bool(kyc), "has_board_resolution": any("board_resolution" in n for n in names),
            "has_collateral_docs": bool(in_dir("collateral")), "kyc_files": kyc,
            "collateral_files": in_dir("collateral"), "total_files": len(files),
            "source": f"storage/documents/{entity_id}",
        }
        declared = cd.get("declared_documents")
        if declared and not files:
            # Synthetic demo borrower: no files on disk; its document set is declared in the demo fixture.
            inventory.update({k: bool(declared.get(k)) for k in ("has_kyc", "has_board_resolution",
                                                                 "has_collateral_docs")})
            inventory["source"] = "synthetic demo fixture (declared documents, not files)"
        return inventory

    @staticmethod
    def _run_etb_analytics(entity_id, cd, extraction_store, etb_store, emit):
        ext = extraction_store.get(entity_id)
        if ext and ext.get("etb_conduct") and entity_id not in etb_store:
            emit("Running ETB conduct analytics...")
            from src.engines.etb_analytics_engine import etb_analysis_to_dict, run_etb_analytics
            etb_store[entity_id] = etb_analysis_to_dict(run_etb_analytics(ext["etb_conduct"], entity_id))
        cd["etb_analysis_data"] = etb_store.get(entity_id)

    @staticmethod
    def _statements_from_documents(entity_id, cd, emit) -> None:
        """GST returns and bank statements on file, read with the prospects' readers when no feed gave the figures:
        the GST aggregate turnover fills gst_data, and the statements' credits are kept as ``statement_credits``
        (all the borrower's banks — not our own account's conduct) for the revenue cross-check."""
        folder = DOCUMENTS_ROOT / entity_id
        if not folder.is_dir():
            return
        from src.flow.acquire import readers
        unread: list[str] = []

        def read_all(sub, reader, combine):
            """Every file in code; then the AI model, if configured, for the ones code could not read."""
            got = {}
            for f in sorted((folder / sub).glob("*.pdf")):
                try:
                    got[f] = reader(f, None)["payload"]
                except Exception:
                    log.warning("Reading %s/%s failed", sub, f.name, exc_info=True)
                    unread.append(f"{sub}/{f.name}")
            left = set(combine(list(got.values())).get("unread") or []) if got else set()
            llm = DataIngestionAgent._reader_llm() if left else None
            for f in [f for f in got if f.name in left and llm]:
                try:
                    got[f] = reader(f, llm)["payload"]
                except Exception:
                    log.warning("AI reading of %s/%s failed", sub, f.name, exc_info=True)
            return combine(list(got.values())) if got else {}

        ext = dict(cd.get("external_data") or {})
        gst = (ext.get("gst_data") or {}).get("payload") or {}
        if not readers.gst_complete(gst) and (folder / "gst").is_dir():
            pl = read_all("gst", readers.read_gst, readers.combine_gst)
            if readers.gst_complete(pl):
                ext["gst_data"] = {"payload": {**gst, **pl},
                                   "provenance": {"via": "document", "document": ", ".join(
                                       f"gst/{d}" for d in pl.get("documents") or [])}}
                cd["external_data"] = ext
                emit(f"GST turnover read from {len(pl.get('documents') or [])} document(s).")
            elif pl:
                part = pl.get("turnover_part_year_months") or {}
                unread += [f"gst/{d}" for d in pl.get("unread") or [] if d] or \
                          [f"GST returns cover {n} of 12 months of FY{k[2:]}" for k, n in part.items()]
        if not cd.get("statement_credits") and any((folder / "banking").glob("*.pdf")):
            pl = read_all("banking", readers.read_bank_statement, readers.combine_bank_statements)
            m = pl.get("months") or []
            unread += [f"banking/{d}" for d in pl.get("unread") or [] if d]
            if len(m) >= 3 and pl.get("total_credits_cr"):
                cd["statement_credits"] = {"credits_cr": pl["total_credits_cr"], "months": len(m),
                                           "period": f"{m[0]['month']} – {m[-1]['month']}",
                                           "document": ", ".join(f"banking/{d}" for d in pl.get("documents") or [])}
                emit(f"Bank credits read from {pl.get('accounts', 1)} account(s) ({len(m)} months).")
            elif m:
                unread.append(f"bank statements cover only {len(m)} month(s)")
        if unread:
            cd["statements_unread"] = sorted(set(unread))
            emit("Not read for the revenue check: " + "; ".join(cd["statements_unread"]) + ".")

    @staticmethod
    def _reader_llm():
        """The AI model for documents in a layout the readers do not know, or None (mock, or not configured)."""
        try:
            from src.core.config_manager import config
            from src.core.llm_provider import create_llm_provider
            llm = create_llm_provider(config.get_active_llm_provider())
            return None if getattr(llm, "name", "") == "mock" else llm
        except Exception:
            return None

    @staticmethod
    def _external_data(cd, emit) -> dict:
        """Cached verified public-record bundle (Probe42). Where the bureau or MCA record is missing and demo
        data is switched on (config/data_sources.yaml ``demo_data``), the borrower's demo file fills it; demo
        records carry ``provenance.via = "demo_file"`` so every screen labels them (fix list E5)."""
        cached = dict(cd.get("external_data") or {})
        if cached:
            emit("Using cached Probe42 external data for validation and CAM context...")
        else:
            emit("No cached verified public-record bundle found. Skipping synthetic fallbacks.")
        if config.get("data_sources", "demo_data", "enabled", default=False):
            borrower = cd.get("borrower")
            eid = getattr(borrower, "entity_id", None) or cd.get("entity_id")
            demo = demo_registry.external_data(eid, getattr(borrower, "cin", None))
            filled = [k for k, v in demo.items() if not (cached.get(k) or {}).get("payload")]
            for k in filled:
                cached[k] = demo[k]
            if filled:
                # the policy engine and the CAM fact builder read company_data["external_data"]
                cd["external_data"] = cached
                emit(f"Demo data used for {', '.join(k.replace('_data', '') for k in filled)} "
                     f"(API not connected) — labelled as demo data.")
        return {key: cached.get(key, {}) for key in
                ("mca_data", "bureau_data", "market_data", "gst_data", "rating_data")}
