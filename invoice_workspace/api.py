import asyncio
import csv
import io
import json
import os
from contextlib import asynccontextmanager
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .api_contracts import (
    Answer,
    Approval,
    ClearWorkspace,
    DocumentCreated,
    DraftEdit,
    FindingDecision,
    MatchDecision,
    OperationStatus,
    Question,
    QuestionAnswer,
    RetentionAction,
    Speech,
    WatchConfiguration,
    WatchStatus,
)
from .config import Settings
from .demo import samples
from .engine import Worker, refresh
from .files import atomic_write_text
from .models import Document
from .policy import ReconciliationPolicy
from .services import WorkspaceService
from .store import now


def create_app(root, watch=None, settings=None):
    # Opt-in for the loopback Next.js development proxy only. Packaged builds
    # use same-origin FastAPI access and do not need this exception.
    development_origin = os.environ.get("INVOICE_DEV_ORIGIN", "")
    if development_origin not in {"", "http://127.0.0.1:3000"}:
        raise ValueError("INVOICE_DEV_ORIGIN must be http://127.0.0.1:3000 or unset")
    application = WorkspaceService(root, settings)
    settings = application.settings
    store = application.store
    worker = Worker(store, watch, settings)

    @asynccontextmanager
    async def lifespan(app):
        try:
            await run_in_threadpool(worker.start)
            yield
        finally:
            await run_in_threadpool(worker.shutdown)

    app = FastAPI(
        title="Invoice workspace",
        lifespan=lifespan,
        max_body_size=21 * 1024 * 1024,
        form_limits={"max_files": 1, "max_fields": 8, "max_part_size": 64 * 1024},
        docs_url=None,
        redoc_url=None,
    )
    app.state.store = store
    document_routes = APIRouter(prefix="/api/documents", tags=["Documents"])
    case_routes = APIRouter(prefix="/api/cases", tags=["Cases and review"])
    draft_routes = APIRouter(prefix="/api/drafts", tags=["Clarification drafts"])
    voice_routes = APIRouter(prefix="/api/voice", tags=["Local voice"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        length = request.headers.get("content-length")
        if length:
            try:
                size = int(length)
                if size < 0:
                    return Response("Invalid content length", status_code=400)
                if size > 21 * 1024 * 1024:
                    return Response("Request exceeds 21 MB", status_code=413)
            except ValueError:
                return Response("Invalid content length", status_code=400)
        try:
            host = request.url.hostname
            port = request.url.port
            if request.url.username or request.url.password or port == 0:
                return Response("Invalid local host", status_code=400)
            origin_url = urlparse(request.headers.get("origin", ""))
        except ValueError:
            return Response("Invalid local URL", status_code=400)
        origin = request.headers.get("origin")
        allowed = {"localhost", "127.0.0.1", "::1"}
        if (request.scope.get("server") or (None,))[0] == "testserver":
            allowed.add("testserver")
        if host not in allowed:
            return Response("Local access only", status_code=403)
        if (
            origin
            and origin != development_origin
            and origin_url.netloc != request.headers.get("host")
        ):
            return Response("Cross-origin access denied", status_code=403)
        if origin and origin_url.scheme != request.url.scheme:
            return Response("Cross-origin scheme denied", status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return Response("Cross-site access denied", status_code=403)
        if (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.url.path.startswith("/api/")
            and request.url.path != "/api/service/stop"
            and not worker.ready
        ):
            return JSONResponse(
                {
                    "detail": "Workspace worker is unavailable; restart the service before changing data"
                },
                status_code=503,
            )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health():
        from importlib.util import find_spec

        return {
            "service_id": getattr(app.state, "service_id", None),
            "workspace": str(store.root),
            "worker_running": worker.ready,
            "worker_ready": worker.ready,
            "worker_error": worker.error,
            "backend": settings.backend,
            "model": settings.model,
            "ocr_enabled": settings.ocr,
            "docling_installed": find_spec("docling") is not None,
            "mlx_installed": find_spec("mlx_lm") is not None,
            "matcher": settings.matcher_path,
            "workflow": settings.mode,
            "budgets": {
                "calls": settings.max_calls,
                "tokens_per_call": settings.max_tokens,
                "job_seconds": settings.job_timeout,
            },
        }

    @app.post("/api/service/stop")
    def stop_service():
        callback = getattr(app.state, "shutdown_callback", None)
        if callback is None:
            raise HTTPException(409, "Service shutdown is not available in this host")
        callback()
        return {"stopping": True}

    @app.get("/api/settings", response_model=Settings)
    def get_settings():
        return settings.model_dump(mode="json")

    @app.get("/api/watch", response_model=WatchStatus)
    def get_watch():
        return worker.watch_configuration()

    @app.put("/api/watch", response_model=WatchStatus)
    def configure_watch(value: WatchConfiguration):
        if not worker.ready:
            raise HTTPException(409, "The workspace worker is unavailable")
        try:
            return worker.configure_watch(value.path, value.enabled)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.put("/api/settings", response_model=OperationStatus)
    def update_settings(value: Settings):
        nonlocal settings
        # Policy changes have their own versioned route; a stale setup form must not revert them.
        from importlib.util import find_spec

        from .inference import ModelService
        from .workflow import Workflow

        if value.backend == "mlx" and (
            not value.model or not Path(value.model).expanduser().is_dir()
        ):
            raise HTTPException(
                422, "Choose an existing downloaded MLX model directory"
            )
        if value.backend == "mlx" and find_spec("mlx_lm") is None:
            raise HTTPException(422, "Install the mlx extra before selecting MLX")
        if value.ocr and (
            not value.ocr_artifacts
            or not Path(value.ocr_artifacts).is_dir()
            or find_spec("docling") is None
        ):
            raise HTTPException(
                422,
                "OCR requires the installed ocr extra and an existing downloaded assets directory",
            )
        if value.matcher_path and not Path(value.matcher_path).is_file():
            raise HTTPException(422, "Matching model file does not exist")
        with worker.graph_lock:
            value = value.model_copy(update={"policy": settings.policy})
            if not worker.ready:
                raise HTTPException(
                    409, "Worker is not available; restart the local service first"
                )
            candidate_service = ModelService(value)
            try:
                candidate = Workflow(store, value, candidate_service)
            except Exception as exc:
                candidate_service.close()
                raise HTTPException(
                    422, "Configuration could not be initialized: " + str(exc)
                )
            try:
                atomic_write_text(
                    store.root / "settings.json", value.model_dump_json(indent=2)
                )
            except Exception:
                candidate.close()
                candidate_service.close()
                raise
            worker.workflow.close()
            worker.service.close()
            worker.workflow = candidate
            worker.service = candidate_service
            worker.settings = value
            application.settings = value
            settings = value
            refresh(store, value)
            store.event(
                "local_configuration_updated",
                json.dumps({"backend": value.backend, "mode": value.mode}),
            )
        return {"ok": True}

    @app.get("/api/diagnostics")
    def diagnostics():
        from .diagnostics import diagnose

        return diagnose(store, settings)

    @app.get("/api/workspace")
    def workspace():
        with store.lock:
            with store.db() as db:
                cases = [
                    {
                        **json.loads(r["result"]),
                        "approved": bool(r["approved"]),
                        "updated": r["updated"],
                    }
                    for r in db.execute("SELECT * FROM cases ORDER BY updated DESC")
                ]
                jobs = [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM jobs ORDER BY created DESC LIMIT 50"
                    )
                ]
                analysis_jobs = [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM case_jobs ORDER BY updated DESC LIMIT 50"
                    )
                ]
                events = [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM events ORDER BY id DESC LIMIT 50"
                    )
                ]
            return dict(
                workflow_states=store.workflow_states(),
                name="Local workspace",
                path=str(store.root),
                documents=store.documents(),
                cases=cases,
                jobs=jobs,
                events=events,
                watch=str(worker.watch) if worker.watch else None,
                analysis_jobs=analysis_jobs,
                worker_error=worker.error,
                capabilities={
                    "matching": settings.matcher_path or "Exact SKU",
                    "ocr": settings.ocr,
                    "llm": settings.backend != "none",
                    "backend": settings.backend,
                    "model": settings.model,
                    "workflow": settings.mode,
                    "voice": bool(settings.voice_model),
                },
            )

    @document_routes.post("", status_code=201, response_model=DocumentCreated)
    async def upload(file: UploadFile):
        filename = Path(file.filename or "document").name
        content = bytearray()
        try:
            while chunk := await file.read(1024 * 1024):
                content.extend(chunk)
                if len(content) > 20 * 1024 * 1024:
                    raise HTTPException(413, "Files must be smaller than 20 MB.")
            ident = await run_in_threadpool(
                application.ingest, filename, bytes(content)
            )
            return {"id": ident}
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        finally:
            await file.close()

    @app.post("/api/demo", status_code=201)
    def demo():
        with store.lock:
            if store.documents():
                raise HTTPException(
                    409, "Sample data can only be loaded into an empty workspace."
                )
            for filename, content in samples():
                store.enqueue(filename, content)
        return {"ok": True}

    def get_doc(doc_id):
        with store.db() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        return row

    @document_routes.get("/{doc_id}/original")
    def original(doc_id: str):
        doc = get_doc(doc_id)
        pdf = doc["filename"].lower().endswith(".pdf")
        return FileResponse(
            store.root / "originals" / doc["id"],
            media_type="application/pdf"
            if pdf
            else (
                {
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".webp": "image/webp",
                    ".tif": "image/tiff",
                    ".tiff": "image/tiff",
                }.get(Path(doc["filename"]).suffix.lower(), "text/plain")
            ),
            filename=doc["filename"],
            content_disposition_type="inline",
        )

    @document_routes.put("/{doc_id}", response_model=OperationStatus)
    def correct(doc_id: str, data: Document, request: Request):
        with store.lock:
            doc = get_doc(doc_id)
            import hashlib

            current = hashlib.sha256(
                ((doc["data"] or "") + doc["metadata"]).encode()
            ).hexdigest()
            if (
                request.headers.get("if-match")
                and request.headers["if-match"] != current
            ):
                raise HTTPException(
                    409,
                    "The extraction changed. Reload it before saving your correction.",
                )
            with store.db() as db:
                # Retain the previous extraction in the local audit history.
                db.execute(
                    "INSERT INTO events(action,detail,created) VALUES (?,?,?)",
                    (
                        "extraction_corrected",
                        json.dumps(
                            {
                                "document": doc_id,
                                "before": json.loads(doc["data"])
                                if doc["data"]
                                else None,
                                "after": data.model_dump(mode="json"),
                            }
                        ),
                        now(),
                    ),
                )
                db.execute(
                    "UPDATE documents SET data=?,state='ready',error=NULL WHERE id=?",
                    (data.model_dump_json(), doc_id),
                )
                db.execute(
                    "UPDATE jobs SET state='superseded' WHERE document_id=? AND state IN ('queued','running','waiting')",
                    (doc_id,),
                )
                metadata = json.loads(doc["metadata"])
                metadata.update(human_verified=True, verification_issues=[])
                if not metadata.get("pages"):
                    if doc["filename"].lower().endswith(".pdf"):
                        from pypdf import PdfReader

                        metadata["pages"] = len(
                            PdfReader(store.root / "originals" / doc_id).pages
                        )
                    else:
                        metadata["pages"] = 1
                if any(line.page > metadata["pages"] for line in data.lines):
                    raise HTTPException(
                        422, "A line references a page outside the original document"
                    )
                db.execute(
                    "UPDATE documents SET metadata=? WHERE id=?",
                    (json.dumps(metadata), doc_id),
                )
                db.execute(
                    "DELETE FROM mappings WHERE invoice_id=? OR order_id=?",
                    (doc_id, doc_id),
                )
                db.execute("DELETE FROM cases WHERE id=?", (doc_id,))
                db.execute("DELETE FROM case_jobs WHERE id=?", (doc_id,))
            store.save_version(
                doc_id, data.model_dump(mode="json"), metadata, "human_correction"
            )
            refresh(store, settings)
        return {"ok": True}

    @case_routes.post("/{case_id}/approval")
    def approve(case_id: str, approval: Approval):
        with worker.graph_lock, store.lock:
            if not worker.ready:
                raise HTTPException(503, "Workspace worker is unavailable")
            with store.db() as db:
                row = db.execute(
                    "SELECT * FROM cases WHERE id=?", (case_id,)
                ).fetchone()
                if not row:
                    raise HTTPException(404, "Case not found")
                if row["updated"] != approval.updated:
                    raise HTTPException(
                        409,
                        "Evidence changed. Review the refreshed case before approving.",
                    )
                result = json.loads(row["result"])
                if (
                    approval.approved
                    and result.get("analysis_state") != "awaiting_approval"
                ):
                    raise HTTPException(
                        409,
                        "Wait for analysis to finish, or retry the failed analysis, before approving.",
                    )
                job = db.execute(
                    "SELECT thread_id FROM case_jobs WHERE id=?", (case_id,)
                ).fetchone()
            if approval.approved and job and job["thread_id"] and worker.workflow:
                with worker.graph_lock:
                    snapshot = worker.workflow.cases.get_state(
                        {"configurable": {"thread_id": job["thread_id"]}}
                    )
                    if snapshot.next:
                        worker.workflow.resume_approval(job["thread_id"], now())
            with store.db() as db:
                db.execute(
                    "UPDATE cases SET approved=? WHERE id=?",
                    (int(approval.approved), case_id),
                )
            store.transition(
                case_id, "completed" if approval.approved else "awaiting_review"
            )
            store.event(
                "report_approved" if approval.approved else "approval_revoked", case_id
            )
        return {"ok": True}

    @case_routes.get("/{case_id}/report")
    def report(case_id: str):
        try:
            data = application.export_report(case_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except PermissionError as exc:
            raise HTTPException(409, str(exc))
        return Response(
            json.dumps(data, indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="reconciliation-{case_id[:8]}.json"'
            },
        )

    @app.get("/api/events")
    async def events(request: Request, after: int | None = Query(default=None, ge=0)):
        def event_batch(cursor):
            with store.db() as db:
                return [
                    dict(row)
                    for row in db.execute(
                        "SELECT id,action FROM events WHERE id>? ORDER BY id LIMIT 50",
                        (cursor,),
                    )
                ]

        start = after
        if start is None and request.headers.get("last-event-id"):
            try:
                start = int(request.headers["last-event-id"])
                if start < 0:
                    raise ValueError
            except ValueError:
                raise HTTPException(400, "Invalid Last-Event-ID")
        if start is None:

            def latest_event_id():
                with store.db() as db:
                    return db.execute(
                        "SELECT COALESCE(MAX(id),0) FROM events"
                    ).fetchone()[0]

            start = await run_in_threadpool(latest_event_id)

        async def stream():
            cursor = start
            while not await request.is_disconnected():
                rows = await run_in_threadpool(event_batch, cursor)
                for row in rows:
                    cursor = row["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(dict(row))}\n\n"
                if not rows:
                    yield ": keepalive\n\n"
                await asyncio.sleep(1)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    @document_routes.post("/{doc_id}/cancel")
    def cancel(doc_id: str):
        get_doc(doc_id)
        with store.db() as db:
            changed = db.execute(
                "UPDATE jobs SET state='cancelled' WHERE document_id=? AND state IN ('queued','running','waiting')",
                (doc_id,),
            ).rowcount
            if changed:
                db.execute(
                    "UPDATE documents SET state='cancelled',error=NULL WHERE id=?",
                    (doc_id,),
                )
        refresh(store, settings)
        store.transition(doc_id, "cancelled")
        store.event("job_cancelled", doc_id)
        return {"ok": True}

    @document_routes.post("/{doc_id}/retry")
    def retry(doc_id: str):
        get_doc(doc_id)
        with store.db() as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE document_id=? AND state IN ('queued','running')",
                (doc_id,),
            ).fetchone()
            if active:
                raise HTTPException(409, "Document is already queued or processing")
            db.execute(
                "INSERT INTO jobs(id,document_id,state,attempts,error,created) VALUES (?,?,'queued',0,NULL,?)",
                (uuid4().hex, doc_id, now()),
            )
            db.execute(
                "UPDATE documents SET state='queued',error=NULL WHERE id=?", (doc_id,)
            )
        refresh(store, settings)
        store.event("job_retried", doc_id)
        return {"ok": True}

    @case_routes.post("/{case_id}/use-rules")
    def use_rules(case_id: str):
        from .workflow import Workflow

        with worker.graph_lock:
            with store.db() as db:
                row = db.execute(
                    "SELECT * FROM cases WHERE id=?", (case_id,)
                ).fetchone()
            if not row:
                raise HTTPException(404, "Case not found")
            previous = json.loads(row["result"])
            if previous.get("analysis_state") not in {"failed", "cancelled"}:
                raise HTTPException(
                    409,
                    "Only failed or cancelled analysis can explicitly switch to deterministic review",
                )
            documents = [
                d for d in store.documents() if d["state"] == "ready" and d["data"]
            ]
            invoice = next((d for d in documents if d["id"] == case_id), None)
            if not invoice:
                raise HTTPException(409, "The source invoice is no longer ready")
            baseline = Workflow(
                store,
                settings.model_copy(update={"backend": "none", "mode": "rules"}),
                worker.service,
            )
            try:
                state = baseline.run_case(
                    invoice, documents, row["fingerprint"] + "-rules"
                )
            finally:
                baseline.close()
            result = {
                **state["result"],
                "investigation": state.get("investigation"),
                "agent_review": state.get("review"),
                "analysis_state": "awaiting_approval",
                "fallback_reason": previous.get("analysis_error")
                or "User cancelled model analysis and explicitly selected deterministic checks",
            }
            with store.lock:
                with store.db() as db:
                    latest = db.execute(
                        "SELECT fingerprint FROM cases WHERE id=?", (case_id,)
                    ).fetchone()
                    if not latest or latest["fingerprint"] != row["fingerprint"]:
                        raise HTTPException(
                            409,
                            "Evidence changed during preparation; review the current case",
                        )
                    db.execute(
                        "UPDATE cases SET result=?,approved=0,updated=? WHERE id=?",
                        (json.dumps(result), now(), case_id),
                    )
                    db.execute(
                        "UPDATE case_jobs SET state='awaiting_approval',thread_id=?,error=NULL WHERE id=?",
                        (state["thread_id"], case_id),
                    )
                store.transition(
                    case_id, "awaiting_review", "Explicit deterministic fallback"
                )
                store.event("deterministic_review_requested", case_id)
        return {"ok": True}

    @case_routes.post("/{case_id}/cancel")
    def cancel_case(case_id: str):
        with store.lock:
            with store.db() as db:
                row = db.execute(
                    "SELECT result FROM cases WHERE id=?", (case_id,)
                ).fetchone()
                if not row:
                    raise HTTPException(404, "Case not found")
                result = json.loads(row["result"])
                result["analysis_state"] = "cancelled"
                db.execute(
                    "UPDATE case_jobs SET state='cancelled' WHERE id=?", (case_id,)
                )
                db.execute(
                    "UPDATE cases SET result=?,approved=0,updated=? WHERE id=?",
                    (json.dumps(result), now(), case_id),
                )
            store.transition(case_id, "cancelled", "Explicit user cancellation")
        return {"ok": True}

    @app.get("/api/policy")
    def current_policy():
        return settings.policy

    @app.put("/api/policy")
    def update_policy(value: ReconciliationPolicy):
        with worker.graph_lock, store.lock:
            if not worker.ready:
                raise HTTPException(503, "Workspace worker is unavailable")
            if value.version == settings.policy.version and value != settings.policy:
                raise HTTPException(
                    409, "Use a new policy version when changing tolerances"
                )
            updated_settings = settings.model_copy(update={"policy": value})
            atomic_write_text(
                store.root / "settings.json", updated_settings.model_dump_json(indent=2)
            )
            settings.policy = value
            refresh(store, settings)
            store.event("policy_updated", value.model_dump_json())
        return {"ok": True}

    @case_routes.post("/{case_id}/retry")
    def retry_case(case_id: str):
        with store.db() as db:
            job = db.execute(
                "SELECT state FROM case_jobs WHERE id=?", (case_id,)
            ).fetchone()
            if not job:
                raise HTTPException(404, "Case not found")
            if job["state"] in {"running", "queued"}:
                raise HTTPException(409, "Analysis is already in progress")
            db.execute(
                "UPDATE case_jobs SET state='queued',attempts=0,error=NULL,available_at=0 WHERE id=?",
                (case_id,),
            )
        store.event("analysis_retried", case_id)
        return {"ok": True}

    @case_routes.post("/{case_id}/matches")
    def match_decision(case_id: str, decision: MatchDecision):
        with store.lock:
            with store.db() as db:
                row = db.execute(
                    "SELECT * FROM cases WHERE id=?", (case_id,)
                ).fetchone()
            if not row:
                raise HTTPException(404, "Case not found")
            if decision.updated != row["updated"]:
                raise HTTPException(
                    409, "Evidence changed. Review the latest match proposals."
                )
            result = json.loads(row["result"])
            proposal = next(
                (
                    p
                    for p in result.get("match_proposals", [])
                    if p["invoice_line"] == decision.invoice_line
                    and p["order_document"] == decision.order_document
                    and p["order_line"] == decision.order_line
                ),
                None,
            )
            if not proposal:
                raise HTTPException(
                    422, "This candidate is not part of the current model proposals"
                )
            with store.db() as db:
                db.execute(
                    "INSERT INTO feedback(supplier,invoice_description,order_description,label,model_version,created) VALUES (?,?,?,?,?,?)",
                    (
                        result["supplier"],
                        proposal["invoice_description"],
                        proposal["order_description"],
                        int(decision.label),
                        proposal["model_version"],
                        now(),
                    ),
                )
                if decision.label:
                    db.execute(
                        "INSERT OR REPLACE INTO mappings VALUES (?,?,?,?,?)",
                        (
                            case_id,
                            decision.invoice_line,
                            decision.order_document,
                            decision.order_line,
                            now(),
                        ),
                    )
            if decision.label:
                refresh(store, settings)
            store.event(
                "match_accepted" if decision.label else "match_rejected",
                json.dumps({"invoice": case_id, "proposal": proposal}),
            )
        return {"ok": True}

    @app.get("/api/feedback.csv")
    def feedback(spreadsheet_safe: bool = True):
        with store.db() as db:
            rows = db.execute(
                "SELECT supplier,invoice_description,order_description,label FROM feedback"
            ).fetchall()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["supplier", "invoice_description", "order_description", "label"]
        )

        def cell(value):
            if (
                spreadsheet_safe
                and isinstance(value, str)
                and (
                    value.startswith(("\t", "\r", "\n"))
                    or value.lstrip().startswith(("=", "+", "-", "@"))
                )
            ):
                return "'" + value
            return value

        writer.writerows([tuple(cell(value) for value in row) for row in rows])
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="reviewed-matches.csv"'
            },
        )

    @case_routes.post("/{case_id}/draft")
    def draft(case_id: str):
        with store.lock:
            with store.db() as db:
                case = db.execute(
                    "SELECT * FROM cases WHERE id=?", (case_id,)
                ).fetchone()
                if not case:
                    raise HTTPException(404, "Case not found")
                existing = db.execute(
                    "SELECT * FROM drafts WHERE case_id=? AND fingerprint=? ORDER BY created DESC LIMIT 1",
                    (case_id, case["fingerprint"]),
                ).fetchone()
                if existing:
                    return dict(existing)
                result = json.loads(case["result"])
                subject = " ".join(
                    f"Clarification requested: {result['number']} / {result['order_number']}".split()
                )[:300]
                detail = "\n".join("- " + f["detail"] for f in result["findings"])
                body = f"Hello,\n\nWe are reviewing invoice {result['number']} against order {result['order_number']}.\n\nThe current local records show:\n{detail or '- No deterministic differences identified.'}\n\nCould you provide the relevant delivery records or clarify these differences? The current records may be incomplete.\n\nThank you."
                ident = uuid4().hex
                db.execute(
                    "INSERT INTO drafts VALUES (?,?,?,?,?,0,?)",
                    (ident, case_id, case["fingerprint"], subject, body, now()),
                )
                created = dict(
                    db.execute("SELECT * FROM drafts WHERE id=?", (ident,)).fetchone()
                )
            store.event("clarification_drafted", case_id)
        return created

    @draft_routes.put("/{draft_id}", response_model=OperationStatus)
    def edit_draft(draft_id: str, value: DraftEdit):
        with store.lock:
            with store.db() as db:
                row = db.execute(
                    "SELECT * FROM drafts WHERE id=?", (draft_id,)
                ).fetchone()
                if not row:
                    raise HTTPException(404, "Draft not found")
                case = db.execute(
                    "SELECT fingerprint FROM cases WHERE id=?", (row["case_id"],)
                ).fetchone()
                if not case or row["fingerprint"] != case["fingerprint"]:
                    raise HTTPException(
                        409, "Evidence changed. Generate a new clarification draft."
                    )
                db.execute(
                    "UPDATE drafts SET subject=?,body=?,approved=? WHERE id=?",
                    (value.subject, value.body, int(value.approved), draft_id),
                )
            store.event("draft_approved" if value.approved else "draft_saved", draft_id)
        return {"ok": True}

    @draft_routes.get("/{draft_id}/export")
    def export_draft(draft_id: str):
        with store.db() as db:
            row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Draft not found")
            case = db.execute(
                "SELECT fingerprint FROM cases WHERE id=?", (row["case_id"],)
            ).fetchone()
        if not row["approved"] or not case or case["fingerprint"] != row["fingerprint"]:
            raise HTTPException(
                409, "Approve a draft based on the current evidence before exporting"
            )
        message = EmailMessage()
        message["Subject"] = row["subject"]
        message["X-Unsent"] = "1"
        message.set_content(row["body"])
        return Response(
            message.as_bytes(),
            media_type="message/rfc822",
            headers={"Content-Disposition": 'attachment; filename="clarification.eml"'},
        )

    @case_routes.post(
        "/{case_id}/question",
        response_model=QuestionAnswer,
        response_model_exclude_none=True,
    )
    def question(case_id: str, value: Question):
        with store.db() as db:
            row = db.execute(
                "SELECT result,fingerprint FROM cases WHERE id=?", (case_id,)
            ).fetchone()
        if not row:
            raise HTTPException(404, "Case not found")
        result = json.loads(row["result"])

        def deterministic_answer(reason=None):
            from .grounding import evidence_summary

            with store.db() as db:
                current = db.execute(
                    "SELECT result FROM cases WHERE id=?", (case_id,)
                ).fetchone()
            if not current:
                raise HTTPException(404, "Case no longer exists")
            summary = evidence_summary(json.loads(current["result"]))
            if reason:
                summary.update(
                    method="deterministic_fallback",
                    model_notice="A model answer was unavailable or could not be accepted. This is the current deterministic case summary; review originals for extraction accuracy.",
                    model_error=str(reason)[:500],
                )
            return summary

        if settings.backend == "none":
            return deterministic_answer()
        if not worker.graph_lock.acquire(blocking=False):
            raise HTTPException(
                409, "The shared model is processing a job. Try again when it is ready."
            )
        try:
            from .grounding import model_facts
            from .inference import parse_json, structured_schema
            from .workflow import SYSTEM

            output, _ = worker.service.generate(
                [
                    {"role": "system", "content": SYSTEM},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "question": value.question,
                                "facts": model_facts(result),
                                "schema": structured_schema(Answer),
                            }
                        ),
                    },
                ],
                max_tokens=768,
                response_schema=structured_schema(Answer),
                cancelled=worker.stop.is_set,
            )
            answer = Answer.model_validate(parse_json(output)).model_dump()
            from .grounding import explanation_issues

            if explanation_issues(answer["answer"], result):
                raise ValueError(
                    "Answer withheld because its factual claims could not be verified"
                )
            known = {
                d["id"]: d
                for d in store.documents()
                if d["id"] in result["document_ids"]
            }
            for ref in answer["citations"]:
                doc = known.get(ref["document_id"])
                if not doc or ref["page"] > int(doc["metadata"].get("pages", 1)):
                    raise ValueError("Answer referenced unavailable evidence")
                ref["number"] = doc["data"]["number"]
            with store.db() as db:
                latest = db.execute(
                    "SELECT fingerprint FROM cases WHERE id=?", (case_id,)
                ).fetchone()
            if not latest or latest["fingerprint"] != row["fingerprint"]:
                raise HTTPException(
                    409,
                    "Evidence changed while the answer was generated. Ask again using the refreshed case.",
                )
            return {**answer, "method": "local_model"}
        except HTTPException:
            raise
        except Exception as exc:
            return deterministic_answer(exc)
        finally:
            worker.graph_lock.release()

    @voice_routes.post("/transcribe")
    async def voice_transcribe(file: UploadFile):
        if not settings.voice_model:
            raise HTTPException(409, "Local voice is not configured")
        try:
            content = await file.read(6 * 1024 * 1024 + 1)
        finally:
            await file.close()
        if len(content) > 6 * 1024 * 1024:
            raise HTTPException(413, "Voice clips must be under 6 MB")
        from .voice import transcribe

        try:
            return await asyncio.to_thread(transcribe, content, settings.voice_model)
        except (ValueError, RuntimeError, TimeoutError) as exc:
            raise HTTPException(422, str(exc))

    @voice_routes.post("/speak")
    def voice_speak(value: Speech):
        from .voice import speak

        try:
            content, mime = speak(value.text, settings.piper_model)
            return Response(content, media_type=mime)
        except (ValueError, RuntimeError, TimeoutError, OSError) as exc:
            raise HTTPException(422, str(exc))

    @case_routes.post("/{case_id}/findings/{finding_id}")
    def finding_decision(case_id: str, finding_id: str, value: FindingDecision):
        with store.lock:
            with store.db() as db:
                row = db.execute(
                    "SELECT * FROM cases WHERE id=?", (case_id,)
                ).fetchone()
                if not row:
                    raise HTTPException(404, "Case not found")
                if row["updated"] != value.updated:
                    raise HTTPException(
                        409, "Evidence changed; review the current finding"
                    )
                result = json.loads(row["result"])
                finding = next(
                    (f for f in result["findings"] if f.get("id") == finding_id), None
                )
                if not finding:
                    raise HTTPException(404, "Finding not found")
                finding["human_decision"] = {
                    "decision": value.decision,
                    "note": value.note,
                    "created": now(),
                }
                if value.decision == "resolved":
                    finding["original_category"] = finding["category"]
                    finding["category"] = "resolved_finding"
                db.execute(
                    "INSERT OR REPLACE INTO finding_decisions VALUES (?,?,?,?,?,?)",
                    (
                        case_id,
                        finding_id,
                        row["fingerprint"],
                        value.decision,
                        value.note,
                        now(),
                    ),
                )
                db.execute(
                    "UPDATE cases SET result=?,approved=0,updated=? WHERE id=?",
                    (json.dumps(result), now(), case_id),
                )
                db.execute("UPDATE drafts SET approved=0 WHERE case_id=?", (case_id,))
            store.event(
                "finding_" + value.decision,
                json.dumps(
                    {"case": case_id, "finding": finding_id, "note": value.note}
                ),
            )
        return {"ok": True}

    @document_routes.get("/{doc_id}/versions")
    def versions(doc_id: str):
        get_doc(doc_id)
        with store.db() as db:
            return [
                {
                    **dict(r),
                    "data": json.loads(r["data"]) if r["data"] else None,
                    "metadata": json.loads(r["metadata"]),
                }
                for r in db.execute(
                    "SELECT * FROM extraction_versions WHERE document_id=? ORDER BY id DESC",
                    (doc_id,),
                )
            ]

    @app.get("/api/retention")
    def retention_preview(days: int = Query(default=90, ge=1, le=36500)):
        from .privacy import Retention

        try:
            return Retention(store).preview(days)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/retention")
    def apply_retention(value: RetentionAction):
        from .privacy import Retention

        with worker.graph_lock, store.lock:
            retention = Retention(store)
            preview = retention.preview(value.days)
            if value.confirmation != preview["confirmation"]:
                raise HTTPException(
                    409,
                    "Retention candidates changed. Preview again before confirming deletion.",
                )
            result = retention.delete(
                [d["id"] for d in preview["eligible"]], worker.workflow
            )
            refresh(store, settings)
            return result

    @app.post("/api/workspace/clear")
    def clear_workspace(value: ClearWorkspace):
        from .privacy import Retention

        with worker.watch_lock, worker.graph_lock, store.lock:
            documents = store.documents()
            if value.confirmation != "DELETE" or value.document_count != len(documents):
                raise HTTPException(
                    409,
                    "Type DELETE and confirm the current document count to remove managed workspace data",
                )
            worker.configure_watch("", False)
            return Retention(store).delete(
                [d["id"] for d in documents], worker.workflow, clear=True
            )

    for router in (document_routes, case_routes, draft_routes, voice_routes):
        app.include_router(router)

    static = Path(__file__).parent / "static"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True), name="web")
    else:

        @app.get("/")
        def no_frontend():
            return Response(
                "Frontend not built. Run npm install && npm run build in web/.",
                media_type="text/plain",
            )

    return app
