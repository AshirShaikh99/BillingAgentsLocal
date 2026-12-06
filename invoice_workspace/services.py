"""Application services shared by the web API and command line."""

import json
import time
from contextlib import ExitStack
from pathlib import Path

from .config import Settings
from .engine import process_case, process_one, refresh
from .files import atomic_write_text
from .inference import ModelService
from .ingestion import SUPPORTED, read_approved_file, validate_file
from .ownership import Ownership
from .store import Store, now


class WorkspaceService:
    def __init__(self, root, settings=None):
        self.store = Store(root)
        config = self.store.root / "settings.json"
        self.settings = settings or (
            Settings.load(config) if config.exists() else Settings()
        )

    def initialize(self):
        path = self.store.root / "settings.json"
        with Ownership(self.store):
            if not path.exists():
                atomic_write_text(path, self.settings.model_dump_json(indent=2))
        return {"workspace": str(self.store.root), "settings": str(path)}

    def ingest(self, filename, content):
        validate_file(filename, content)
        return self.store.enqueue(Path(filename).name, content)

    def import_folder(self, folder, *, deadline=None):
        folder = Path(folder).resolve(strict=True)
        if not folder.is_dir():
            raise ValueError("Document path must be a folder")
        with self.store.db() as db:
            db.execute(
                "INSERT OR IGNORE INTO approved_folders VALUES (?,?)",
                (str(folder), now()),
            )
        ids = []
        rejected = []
        for path in sorted(folder.iterdir()):
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError(
                    "Folder import exceeded the batch deadline; imported documents remain queued"
                )
            if (
                path.is_symlink()
                or not path.is_file()
                or path.suffix.lower() not in SUPPORTED
            ):
                continue
            if path.stat().st_size > 20 * 1024 * 1024:
                rejected.append({"file": path.name, "error": "File exceeds 20 MB"})
                continue
            try:
                ids.append(self.ingest(path.name, read_approved_file(path, folder)))
            except ValueError as exc:
                rejected.append({"file": path.name, "error": str(exc)})
        return {"imported": ids, "rejected": rejected}

    def status(self):
        with self.store.db() as db:
            cases = [
                {
                    **json.loads(r["result"]),
                    "approved": bool(r["approved"]),
                    "updated": r["updated"],
                }
                for r in db.execute("SELECT * FROM cases ORDER BY updated DESC")
            ]
            jobs = [
                dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY created DESC")
            ]
            analysis = [
                dict(r)
                for r in db.execute("SELECT * FROM case_jobs ORDER BY updated DESC")
            ]
            transitions = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM workflow_transitions ORDER BY id DESC LIMIT 100"
                )
            ]
            leases = [dict(r) for r in db.execute("SELECT * FROM worker_leases")]
            watch = db.execute(
                "SELECT value FROM workspace_settings WHERE key='watch'"
            ).fetchone()
        latest = {}
        for row in transitions:
            latest.setdefault(row["entity_id"], row["state"])
        return {
            "workspace": str(self.store.root),
            "documents": self.store.documents(),
            "cases": cases,
            "jobs": jobs,
            "analysis_jobs": analysis,
            "workflow_states": latest,
            "leases": leases,
            "watch": json.loads(watch[0]) if watch else {"path": "", "enabled": False},
        }

    def process(self, timeout=300, *, retry_failed=False, folder=None):
        from .workflow import Workflow

        if timeout <= 0:
            raise ValueError("Batch timeout must be positive")
        deadline = time.monotonic() + timeout
        with Ownership(self.store), ExitStack() as cleanup:
            imported = (
                self.import_folder(folder, deadline=deadline)
                if folder is not None
                else None
            )
            if retry_failed:
                # Acquire ownership before changing queues owned by a live service.
                # Waiting extractions require corrected input, not automatic retries.
                with self.store.db() as db:
                    db.execute(
                        "UPDATE documents SET state='queued',error=NULL WHERE id IN (SELECT document_id FROM jobs WHERE state IN ('failed','cancelled'))"
                    )
                    db.execute(
                        "UPDATE jobs SET state='queued',attempts=0,available_at=0,error=NULL WHERE state IN ('failed','cancelled')"
                    )
                    db.execute(
                        "UPDATE case_jobs SET state='queued',attempts=0,available_at=0,error=NULL WHERE state IN ('failed','cancelled')"
                    )
            service = ModelService(self.settings)
            cleanup.callback(service.close)
            workflow = Workflow(self.store, self.settings, service)
            cleanup.callback(workflow.close)
            cleanup.callback(self.store.requeue_running)
            refresh(self.store, self.settings)
            while time.monotonic() < deadline:
                if process_one(
                    self.store,
                    workflow,
                    self.settings,
                    stopping=lambda: time.monotonic() >= deadline,
                ):
                    continue
                if process_case(
                    self.store,
                    workflow,
                    self.settings,
                    stopping=lambda: time.monotonic() >= deadline,
                ):
                    continue
                with self.store.db() as db:
                    queued = db.execute(
                        "SELECT MIN(available_at) FROM (SELECT available_at FROM jobs WHERE state='queued' UNION ALL SELECT available_at FROM case_jobs WHERE state='queued')"
                    ).fetchone()[0]
                if queued is None:
                    break
                time.sleep(min(1, max(0.05, queued - time.time())))
            else:
                raise TimeoutError(
                    "Batch deadline exceeded; queued work remains persisted for resume"
                )
            result = self.status()
            result["ingestion"] = imported
            return result

    def resume(self, timeout=300):
        return self.process(timeout, retry_failed=True)

    def export_report(self, case_id):
        with self.store.db() as db:
            row = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if not row:
            raise LookupError("Case not found")
        if not row["approved"]:
            raise PermissionError(
                "Approve this report in the interface before exporting"
            )
        return {
            **json.loads(row["result"]),
            "report_approved": True,
            "exported_at": now(),
            "notice": "Human review of this report does not authorize payment.",
        }
