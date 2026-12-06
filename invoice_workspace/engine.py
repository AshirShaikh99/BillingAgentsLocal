import hashlib
import json
import threading
import time
from pathlib import Path

from .config import Settings
from .inference import Cancelled, ModelService
from .ingestion import SUPPORTED, read_approved_file, validate_file
from .models import Document
from .reconcile import reconcile
from .store import now
from .versions import WORKFLOW_CONTRACT_VERSION


def refresh(store, settings=None):
    settings = settings or Settings()
    with store.lock:
        documents = [
            d for d in store.documents() if d["state"] == "ready" and d["data"]
        ]
        ready_invoice_ids = {
            d["id"] for d in documents if d["data"]["kind"] == "invoice"
        }
        with store.db() as db:
            for row in db.execute("SELECT id FROM cases").fetchall():
                if row["id"] not in ready_invoice_ids:
                    db.execute("DELETE FROM cases WHERE id=?", (row["id"],))
                    db.execute("DELETE FROM case_jobs WHERE id=?", (row["id"],))
                    db.execute(
                        "UPDATE drafts SET approved=0 WHERE case_id=?", (row["id"],)
                    )
        for doc in documents:
            if doc["data"]["kind"] != "invoice":
                continue
            result = reconcile(doc, documents, settings.policy)
            source_fingerprint = result.pop("fingerprint")
            related_metadata = [
                (d["id"], d["metadata"])
                for d in documents
                if d["id"] in result["document_ids"]
            ]
            matcher_hash = None
            if settings.matcher_path:
                matcher_hash = hashlib.sha256(
                    Path(settings.matcher_path).read_bytes()
                ).hexdigest()
            manifest = Path(settings.model).expanduser() / "download-manifest.json"
            model_manifest_hash = (
                hashlib.sha256(manifest.read_bytes()).hexdigest()
                if settings.backend == "mlx" and manifest.is_file()
                else None
            )
            fingerprint = hashlib.sha256(
                json.dumps(
                    {
                        "workflow_contract": WORKFLOW_CONTRACT_VERSION,
                        "model_manifest_hash": model_manifest_hash,
                        "sources": source_fingerprint,
                        "metadata": related_metadata,
                        "settings": settings.model_dump(mode="json"),
                        "matcher_hash": matcher_hash,
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            with store.db() as db:
                old = db.execute(
                    "SELECT fingerprint FROM cases WHERE id=?", (doc["id"],)
                ).fetchone()
                if old and old["fingerprint"] == fingerprint:
                    continue
                result["analysis_state"] = "queued"
                db.execute(
                    """INSERT INTO cases VALUES (?,?,?,0,?) ON CONFLICT(id) DO UPDATE SET
                    result=excluded.result,fingerprint=excluded.fingerprint,approved=0,updated=excluded.updated""",
                    (doc["id"], json.dumps(result), fingerprint, now()),
                )
                db.execute(
                    "INSERT INTO case_jobs(id,fingerprint,state,attempts,error,thread_id,updated) VALUES (?,?,'queued',0,NULL,NULL,?) ON CONFLICT(id) DO UPDATE SET fingerprint=excluded.fingerprint,state='queued',attempts=0,error=NULL,thread_id=NULL,available_at=0,updated=excluded.updated",
                    (doc["id"], fingerprint, now()),
                )
                db.execute("UPDATE drafts SET approved=0 WHERE case_id=?", (doc["id"],))


def process_one(store, workflow=None, settings=None, *, stopping=lambda: False):
    settings = settings or Settings()
    with store.db() as db:
        job = db.execute(
            "SELECT * FROM jobs WHERE state='queued' AND attempts<3 AND available_at<=? ORDER BY created LIMIT 1",
            (time.time(),),
        ).fetchone()
        if not job:
            return False
        db.execute(
            "UPDATE jobs SET state='running',attempts=attempts+1 WHERE id=?",
            (job["id"],),
        )
        doc = db.execute(
            "SELECT * FROM documents WHERE id=?", (job["document_id"],)
        ).fetchone()
        db.execute("UPDATE documents SET state='processing' WHERE id=?", (doc["id"],))

    store.transition(doc["id"], "parsing", "Extraction started")

    def cancelled():
        if stopping():
            return True
        with store.db() as db:
            state = db.execute(
                "SELECT state FROM jobs WHERE id=?", (job["id"],)
            ).fetchone()
        return not state or state["state"] != "running"

    try:
        if workflow:
            state = workflow.extract(doc, job["id"], cancelled)
            data, metadata = state["data"], state["metadata"]
        else:
            # Pure structured import path is useful for isolated deterministic evaluation.
            if not doc["filename"].lower().endswith(".json"):
                raise ValueError(
                    "Configure the workflow or enter a verified extraction for PDF documents"
                )
            data = Document.model_validate_json(
                (store.root / "originals" / doc["id"]).read_bytes()
            ).model_dump(mode="json")
            if any(item["page"] != 1 for item in data["lines"]):
                raise ValueError("JSON source page must be 1")
            metadata = {
                "method": "structured_json",
                "pages": 1,
                "human_verified": False,
            }
        issues = metadata.get("verification_issues", [])
        with store.lock:
            if cancelled():
                return True
            with store.db() as db:
                db.execute(
                    "UPDATE documents SET data=?,metadata=?,state=?,error=? WHERE id=?",
                    (
                        json.dumps(data),
                        json.dumps(metadata),
                        "needs_input" if issues else "ready",
                        "; ".join(issues) or None,
                        doc["id"],
                    ),
                )
                db.execute(
                    "UPDATE jobs SET state=?,error=? WHERE id=?",
                    (
                        "waiting" if issues else "complete",
                        "; ".join(issues) or None,
                        job["id"],
                    ),
                )
            store.save_version(doc["id"], data, metadata, "automatic")
            store.transition(
                doc["id"],
                "awaiting_documents" if issues else "matching",
                "; ".join(issues),
            )
            refresh(store, settings)
        store.event(
            "extraction_complete" if not issues else "extraction_waiting",
            doc["filename"],
        )
    except Cancelled:
        with store.db() as db:
            state = db.execute(
                "SELECT state FROM jobs WHERE id=?", (job["id"],)
            ).fetchone()
        if state and state["state"] == "cancelled":
            store.transition(doc["id"], "cancelled", "Explicit task cancellation")
            store.event("job_cancelled", doc["filename"])
        else:
            store.event("job_superseded", doc["filename"])
    except Exception as exc:
        transient = isinstance(exc, (TimeoutError, ConnectionError, OSError)) or type(
            exc
        ).__module__.startswith("httpx")
        retry = transient and job["attempts"] + 1 < 3
        terminal = transient and not retry
        with store.db() as db:
            active = db.execute(
                "SELECT state FROM jobs WHERE id=?", (job["id"],)
            ).fetchone()
            if active["state"] == "running":
                db.execute(
                    "UPDATE documents SET state=?,error=? WHERE id=?",
                    (
                        "queued" if retry else "failed" if terminal else "needs_input",
                        str(exc)[:2000],
                        doc["id"],
                    ),
                )
                db.execute(
                    "UPDATE jobs SET state=?,error=? WHERE id=?",
                    (
                        "queued" if retry else "failed" if terminal else "waiting",
                        str(exc)[:2000],
                        job["id"],
                    ),
                )
        with store.db() as db:
            if retry:
                db.execute(
                    "UPDATE jobs SET available_at=? WHERE id=?",
                    (time.time() + 2 ** (job["attempts"] + 1), job["id"]),
                )
        store.transition(
            doc["id"],
            "queued" if retry else "failed" if terminal else "awaiting_documents",
            str(exc)[:500],
        )
        store.event(
            "extraction_retry" if retry else "extraction_waiting",
            doc["filename"] + ": " + str(exc)[:500],
        )
    return True


def process_case(store, workflow, settings, *, stopping=lambda: False):
    with store.db() as db:
        job = db.execute(
            "SELECT * FROM case_jobs WHERE state='queued' AND attempts<3 AND available_at<=? ORDER BY updated LIMIT 1",
            (time.time(),),
        ).fetchone()
        if not job:
            return False
        db.execute(
            "UPDATE case_jobs SET state='running',attempts=attempts+1 WHERE id=?",
            (job["id"],),
        )

    def cancelled():
        if stopping():
            return True
        with store.db() as db:
            current = db.execute(
                "SELECT state,fingerprint FROM case_jobs WHERE id=?", (job["id"],)
            ).fetchone()
        return (
            not current
            or current["state"] != "running"
            or current["fingerprint"] != job["fingerprint"]
        )

    try:
        documents = [
            d for d in store.documents() if d["state"] == "ready" and d["data"]
        ]
        invoice = next(d for d in documents if d["id"] == job["id"])
        state = workflow.run_case(invoice, documents, job["fingerprint"], cancelled)
        result = {
            **state["result"],
            "investigation": state.get("investigation"),
            "agent_review": state.get("review"),
            "analysis_state": "awaiting_approval",
        }
        with store.lock:
            if cancelled():
                return True
            with store.db() as db:
                db.execute(
                    "UPDATE cases SET result=?,updated=? WHERE id=? AND fingerprint=?",
                    (json.dumps(result), now(), job["id"], job["fingerprint"]),
                )
                db.execute(
                    "UPDATE case_jobs SET state='awaiting_approval',thread_id=?,error=NULL WHERE id=?",
                    (state["thread_id"], job["id"]),
                )
        missing = any(
            f["category"] == "missing_supporting_evidence" for f in result["findings"]
        )
        store.transition(
            job["id"], "awaiting_documents" if missing else "awaiting_review"
        )
        store.event("case_prepared", invoice["data"]["number"])
    except Cancelled:
        store.event("analysis_cancelled", job["id"])
    except Exception as exc:
        retry = job["attempts"] + 1 < 3
        with store.lock:
            if cancelled():
                return True
            with store.db() as db:
                db.execute(
                    "UPDATE case_jobs SET state=?,error=? WHERE id=?",
                    ("queued" if retry else "failed", str(exc)[:2000], job["id"]),
                )
                if not retry:
                    row = db.execute(
                        "SELECT result FROM cases WHERE id=?", (job["id"],)
                    ).fetchone()
                    result = json.loads(row["result"])
                    result["analysis_state"] = "failed"
                    result["analysis_error"] = str(exc)[:1000]
                    db.execute(
                        "UPDATE cases SET result=?,updated=? WHERE id=?",
                        (json.dumps(result), now(), job["id"]),
                    )
        with store.db() as db:
            if retry:
                db.execute(
                    "UPDATE case_jobs SET available_at=? WHERE id=?",
                    (time.time() + 2 ** (job["attempts"] + 1), job["id"]),
                )
        store.transition(job["id"], "queued" if retry else "failed", str(exc)[:500])
        store.event("analysis_retry" if retry else "analysis_failed", str(exc)[:1000])
    return True


class Worker:
    def __init__(self, store, watch=None, settings=None):
        self.store = store
        self.watch_lock = threading.RLock()
        self.explicit_watch = watch
        with store.db() as db:
            saved = db.execute(
                "SELECT value FROM workspace_settings WHERE key='watch'"
            ).fetchone()
        saved = json.loads(saved[0]) if saved else {}
        self.watch = (
            Path(watch).expanduser().resolve()
            if watch
            else (
                Path(saved["path"])
                if saved.get("enabled") and saved.get("path")
                else None
            )
        )
        self.settings = settings or Settings()
        self.stop = threading.Event()
        self.started = threading.Event()
        self.thread = threading.Thread(
            target=self.run, name="invoice-workspace", daemon=False
        )
        self.service = ModelService(self.settings)
        self.workflow = None
        self.graph_lock = threading.RLock()
        self.error = None
        self.ownership = None

    @property
    def ready(self):
        return (
            self.started.is_set()
            and self.thread.is_alive()
            and not self.stop.is_set()
            and self.error is None
        )

    def start(self):
        self.thread.start()
        if not self.started.wait(timeout=30):
            self.stop.set()
            raise RuntimeError("Workspace worker initialization exceeded 30 seconds")
        if self.error:
            raise RuntimeError("Workspace worker could not start: " + self.error)

    def shutdown(self):
        self.stop.set()
        try:
            self.service.close()
        finally:
            if self.thread.ident is not None:
                self.thread.join(timeout=15)
                if self.thread.is_alive():
                    raise RuntimeError(
                        "Workspace worker did not finish shutdown; ownership remains held until it exits"
                    )

    def watch_configuration(self):
        with self.watch_lock:
            with self.store.db() as db:
                row = db.execute(
                    "SELECT value FROM workspace_settings WHERE key='watch'"
                ).fetchone()
            value = json.loads(row[0]) if row else {"path": "", "enabled": False}
            return {
                **value,
                "available": bool(self.watch and self.watch.is_dir()),
                "worker_running": self.ready,
            }

    def configure_watch(self, path, enabled):
        folder = Path(path).expanduser() if path else None
        if enabled:
            if not folder or folder.is_symlink():
                raise ValueError("Choose an existing folder, not a symbolic link")
            try:
                folder = folder.resolve(strict=True)
            except OSError as exc:
                raise ValueError("The approved folder is unavailable") from exc
            if not folder.is_dir():
                raise ValueError("The approved path must be a folder")
        value = {"path": str(folder.resolve()) if folder else "", "enabled": enabled}
        with self.watch_lock:
            with self.store.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO workspace_settings VALUES ('watch',?)",
                    (json.dumps(value),),
                )
                if enabled:
                    db.execute(
                        "INSERT OR IGNORE INTO approved_folders VALUES (?,?)",
                        (value["path"], now()),
                    )
            self.watch = folder if enabled else None
            self.missing_watch_reported = False
        self.store.event("watch_enabled" if enabled else "watch_paused", value["path"])
        return self.watch_configuration()

    def run(self):
        from .workflow import Workflow

        try:
            from .ownership import Ownership

            self.ownership = Ownership(self.store).acquire()
            if self.explicit_watch:
                self.configure_watch(str(self.explicit_watch), True)
            self.workflow = Workflow(self.store, self.settings, self.service)
            refresh(self.store, self.settings)
            self.started.set()
            while not self.stop.is_set():
                try:
                    if self.watch:
                        self.scan()
                    with self.graph_lock:
                        imported = process_one(
                            self.store,
                            self.workflow,
                            self.settings,
                            stopping=self.stop.is_set,
                        )
                        if not imported:
                            process_case(
                                self.store,
                                self.workflow,
                                self.settings,
                                stopping=self.stop.is_set,
                            )
                except Exception as exc:
                    self.store.event("worker_error", str(exc)[:1000])
                self.stop.wait(0.5)
        except Exception as exc:
            self.error = str(exc)
            self.store.event("worker_startup_failed", self.error)
        finally:
            self.started.set()
            with self.graph_lock:
                try:
                    self.service.close()
                finally:
                    try:
                        if self.workflow:
                            self.workflow.close()
                    finally:
                        if self.ownership and self.ownership.handle:
                            try:
                                self.store.requeue_running()
                            finally:
                                self.ownership.release()

    def scan(self):
        with self.watch_lock:
            if self.watch is not None:
                self._scan(self.watch)

    def _scan(self, folder):
        with self.store.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS watched(path TEXT PRIMARY KEY,signature TEXT NOT NULL)"
            )
        if folder.is_symlink() or not folder.is_dir():
            if not getattr(self, "missing_watch_reported", False):
                self.store.event("watch_unavailable", str(folder))
                self.missing_watch_reported = True
            return
        self.missing_watch_reported = False
        for path in folder.iterdir():
            if (
                path.is_symlink()
                or not path.is_file()
                or path.suffix.lower() not in SUPPORTED
            ):
                continue
            stat = path.stat()
            if stat.st_size > 20 * 1024 * 1024 or time.time() - stat.st_mtime < 2:
                continue
            signature = f"{stat.st_mtime_ns}:{stat.st_size}"
            with self.store.db() as db:
                old = db.execute(
                    "SELECT signature FROM watched WHERE path=?", (str(path),)
                ).fetchone()
            if old and old["signature"] == signature:
                continue

            try:
                content = read_approved_file(path, folder)
                validate_file(path.name, content)
            except ValueError as exc:
                self.store.event("import_rejected", path.name + ": " + str(exc))
                with self.store.db() as db:
                    db.execute(
                        "INSERT OR REPLACE INTO watched VALUES (?,?)",
                        (str(path), signature),
                    )
                continue
            self.store.enqueue(path.name, content)
            with self.store.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO watched VALUES (?,?)",
                    (str(path), signature),
                )
