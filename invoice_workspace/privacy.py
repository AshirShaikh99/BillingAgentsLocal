"""Explicit local retention/deletion controls over managed records only."""

import hashlib
import json
from datetime import datetime, timedelta, timezone


class Retention:
    def __init__(self, store):
        self.store = store

    def preview(self, days):
        if days < 1:
            raise ValueError("Retention must be at least one day")
        threshold = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self.store.db() as db:
            protected = set()
            protected.update(
                row["id"]
                for row in db.execute("SELECT id FROM documents WHERE state!='ready'")
            )
            for row in db.execute("SELECT result FROM cases WHERE approved=0"):
                protected.update(json.loads(row["result"])["document_ids"])
            docs = [
                dict(r)
                for r in db.execute(
                    "SELECT id,filename,created FROM documents WHERE created<?",
                    (threshold,),
                )
                if r["id"] not in protected
            ]
        signature = hashlib.sha256(
            json.dumps(docs, sort_keys=True).encode()
        ).hexdigest()
        return {
            "days": days,
            "eligible": docs,
            "protected_unreviewed_documents": len(protected),
            "confirmation": signature,
            "notice": "Only the listed managed originals and dependent records will be removed. Unreviewed case evidence is protected. This is not secure erasure.",
        }

    def delete(self, ids, workflow=None, clear=False):
        with self.store.lock:
            if workflow is None and (self.store.root / "checkpoints.sqlite3").exists():
                raise ValueError(
                    "Checkpoint storage must be available before removing managed evidence"
                )
            with self.store.db() as db:
                existing = {r["id"] for r in db.execute("SELECT id FROM documents")}
                ids = set(ids) & existing
                for ident in ids:
                    for directory in ["originals", "artifacts"]:
                        parent = self.store.root / directory
                        if parent.is_symlink():
                            raise ValueError(
                                "Managed storage directory is a symlink; deletion stopped"
                            )
                        if parent.exists():
                            for path in parent.iterdir():
                                # IDs are generated hex; only exact managed blob/artifact names qualify.
                                if path.name == ident or path.name.startswith(
                                    ident + "."
                                ):
                                    if path.is_file() and not path.is_symlink():
                                        path.unlink()
                    db.execute("DELETE FROM documents WHERE id=?", (ident,))
                    db.execute("DELETE FROM jobs WHERE document_id=?", (ident,))
                    db.execute(
                        "DELETE FROM extraction_versions WHERE document_id=?", (ident,)
                    )
                    db.execute(
                        "DELETE FROM mappings WHERE invoice_id=? OR order_id=?",
                        (ident, ident),
                    )
                for case in db.execute("SELECT id,result FROM cases").fetchall():
                    if ids.intersection(json.loads(case["result"])["document_ids"]):
                        db.execute("DELETE FROM cases WHERE id=?", (case["id"],))
                        db.execute("DELETE FROM case_jobs WHERE id=?", (case["id"],))
                        db.execute("DELETE FROM drafts WHERE case_id=?", (case["id"],))
                        db.execute(
                            "DELETE FROM finding_decisions WHERE case_id=?",
                            (case["id"],),
                        )
                # Workflow checkpoints may contain copies of related evidence. Clear all checkpoints on purge.
                if workflow:
                    has_checkpoints = workflow.conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoints'"
                    ).fetchone()
                    threads = (
                        [
                            r[0]
                            for r in workflow.conn.execute(
                                "SELECT DISTINCT thread_id FROM checkpoints"
                            )
                        ]
                        if has_checkpoints
                        else []
                    )
                    for thread in threads:
                        workflow.saver.delete_thread(thread)
                    # Every graph was purged to remove historical evidence copies.
                    # Rebuild retained cases instead of leaving approvals pointing
                    # at approval checkpoints that no longer exist.
                    if not clear:
                        for case in db.execute(
                            "SELECT id,result FROM cases"
                        ).fetchall():
                            result = json.loads(case["result"])
                            for key in (
                                "investigation",
                                "agent_review",
                                "analysis_error",
                                "fallback_reason",
                            ):
                                result.pop(key, None)
                            result["analysis_state"] = "queued"
                            db.execute(
                                "UPDATE cases SET result=?,approved=0,updated=? WHERE id=?",
                                (
                                    json.dumps(result),
                                    datetime.now(timezone.utc).isoformat(),
                                    case["id"],
                                ),
                            )
                        db.execute(
                            "UPDATE case_jobs SET state='queued',attempts=0,available_at=0,error=NULL,thread_id=NULL"
                        )
                        db.execute("UPDATE drafts SET approved=0")
                if clear:
                    for table in [
                        "feedback",
                        "events",
                        "workflow_transitions",
                        "finding_decisions",
                        "mappings",
                        "drafts",
                        "jobs",
                        "cases",
                        "case_jobs",
                        "extraction_versions",
                        "approved_folders",
                        "workspace_settings",
                    ]:
                        db.execute(f"DELETE FROM {table}")
                else:
                    # Audit values can include before/after text; purge those copies of removed records too.
                    db.execute("DELETE FROM events")
                    db.execute("DELETE FROM workflow_transitions")
                    db.execute("DELETE FROM feedback")
            with self.store.db() as db:
                db.execute("VACUUM")
        return {
            "deleted_documents": len(ids),
            "models_preserved": True,
            "unmanaged_files_preserved": True,
            "retained_cases_requeued": not clear,
            "notice": "Managed workspace data was removed; downloaded exports and OS backups are outside this control. No secure-erasure guarantee.",
        }
