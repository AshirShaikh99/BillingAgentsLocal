import hashlib
import json
import os
import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        for name in [
            "originals",
            "artifacts",
            "workspace.sqlite3",
            "checkpoints.sqlite3",
            ".worker.lock",
            "settings.json",
            "service.json",
        ]:
            if (self.root / name).is_symlink():
                raise ValueError("Managed workspace paths must not be symlinks")
        (self.root / "originals").mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.migrate()

    def migrate(self):
        with self.db() as db:
            paths = sorted((Path(__file__).parent / "migrations").glob("*.sql"))
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='schema_migrations'"
            ).fetchone():
                applied = {
                    r[0] for r in db.execute("SELECT version FROM schema_migrations")
                }
                if all(int(path.name.split("_", 1)[0]) in applied for path in paths):
                    return
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied TEXT NOT NULL)"
            )
            applied = {
                r[0] for r in db.execute("SELECT version FROM schema_migrations")
            }
            for path in paths:
                version = int(path.name.split("_", 1)[0])
                if version in applied:
                    continue
                for statement in path.read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(
                    "INSERT INTO schema_migrations VALUES (?,?)", (version, now())
                )

    def recover(self):
        # Only the holder of the exclusive workspace ownership lock may call this.
        with self.db() as db:
            exhausted = {
                row[0]
                for row in db.execute(
                    "SELECT document_id FROM jobs WHERE state IN ('queued','running') AND attempts>=3 UNION SELECT id FROM case_jobs WHERE state IN ('queued','running') AND attempts>=3"
                )
            }
            db.execute(
                "UPDATE documents SET state='failed',error='Retry budget exhausted during interrupted extraction' WHERE id IN (SELECT document_id FROM jobs WHERE state IN ('queued','running') AND attempts>=3)"
            )
            db.execute(
                "UPDATE jobs SET state='failed',error='Interrupted at retry budget' WHERE state IN ('queued','running') AND attempts>=3"
            )
            db.execute(
                "UPDATE jobs SET state='queued',available_at=0 WHERE state='running'"
            )
            db.execute(
                "UPDATE case_jobs SET state='failed',error='Interrupted at retry budget' WHERE state IN ('queued','running') AND attempts>=3"
            )
            for case in db.execute(
                "SELECT cases.id,cases.result FROM cases JOIN case_jobs ON cases.id=case_jobs.id WHERE case_jobs.state='failed' AND case_jobs.error='Interrupted at retry budget'"
            ).fetchall():
                if case["id"] not in exhausted:
                    continue
                result = json.loads(case["result"])
                result.update(
                    analysis_state="failed",
                    analysis_error="Interrupted at retry budget; explicitly retry to continue",
                )
                db.execute(
                    "UPDATE cases SET result=?,updated=? WHERE id=?",
                    (json.dumps(result), now(), case["id"]),
                )
            for ident in exhausted:
                db.execute(
                    "INSERT INTO workflow_transitions(entity_id,state,detail,created) VALUES (?,'failed','Interrupted at retry budget',?)",
                    (ident, now()),
                )
            db.execute(
                "UPDATE case_jobs SET state='queued',available_at=0 WHERE state='running'"
            )

    def requeue_running(self):
        """Only the current workspace owner calls this after processing stops."""
        with self.db() as db:
            db.execute(
                "UPDATE documents SET state='queued' WHERE id IN (SELECT document_id FROM jobs WHERE state='running')"
            )
            db.execute(
                "UPDATE jobs SET state='queued',available_at=0 WHERE state='running'"
            )
            db.execute(
                "UPDATE case_jobs SET state='queued',available_at=0 WHERE state='running'"
            )

    def transition(self, entity_id, state, detail=""):
        allowed = {
            "queued",
            "parsing",
            "matching",
            "investigating",
            "validating",
            "awaiting_documents",
            "awaiting_review",
            "completed",
            "failed",
            "cancelled",
        }
        if state not in allowed:
            raise ValueError("Invalid workflow state")
        with self.db() as db:
            db.execute(
                "INSERT INTO workflow_transitions(entity_id,state,detail,created) VALUES (?,?,?,?)",
                (entity_id, state, detail, now()),
            )

    def save_version(self, doc_id, data, metadata, source):
        with self.db() as db:
            db.execute(
                "INSERT INTO extraction_versions(document_id,data,metadata,source,created) VALUES (?,?,?,?,?)",
                (doc_id, json.dumps(data), json.dumps(metadata), source, now()),
            )

    @contextmanager
    def db(self):
        with self.lock:
            options = {"isolation_level": "DEFERRED"}
            if sys.version_info >= (3, 12):
                options["autocommit"] = sqlite3.LEGACY_TRANSACTION_CONTROL
            db = sqlite3.connect(self.root / "workspace.sqlite3", timeout=30, **options)
            try:
                db.execute("PRAGMA busy_timeout=30000")
                db.row_factory = sqlite3.Row
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

    def event(self, action, detail):
        with self.db() as db:
            db.execute(
                "INSERT INTO events(action,detail,created) VALUES (?,?,?)",
                (action, detail, now()),
            )

    def enqueue(self, filename, content):
        digest = hashlib.sha256(content).hexdigest()
        with self.lock:
            with self.db() as db:
                existing = db.execute(
                    "SELECT id FROM documents WHERE sha256=?", (digest,)
                ).fetchone()
            if existing:
                self.event(
                    "duplicate_import",
                    filename + ": original already preserved as " + existing["id"],
                )
                return existing["id"]
            return self._enqueue_new(filename, content, digest)

    def _enqueue_new(self, filename, content, digest):
        doc_id = uuid4().hex
        # Store only generated IDs on disk, never user-controlled paths.
        original = self.root / "originals" / doc_id
        created = False
        try:
            with original.open("xb") as stream:
                created = True
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            with self.db() as db:
                db.execute(
                    "INSERT INTO documents(id,filename,data,state,error,created,metadata,sha256) VALUES (?,?,NULL,'queued',NULL,?,'{}',?)",
                    (doc_id, filename, now(), digest),
                )
                db.execute(
                    "INSERT INTO jobs(id,document_id,state,attempts,error,created) VALUES (?,?,'queued',0,NULL,?)",
                    (uuid4().hex, doc_id, now()),
                )
        except BaseException as exc:
            if created:
                original.unlink(missing_ok=True)
            if isinstance(exc, sqlite3.IntegrityError):
                with self.db() as db:
                    existing = db.execute(
                        "SELECT id FROM documents WHERE sha256=?", (digest,)
                    ).fetchone()
                if existing:
                    return existing["id"]
            raise
        self.transition(doc_id, "queued", "Document imported")
        self.event("document_imported", filename)
        return doc_id

    def documents(self):
        with self.db() as db:
            rows = db.execute(
                "SELECT * FROM documents ORDER BY created DESC"
            ).fetchall()
        with self.db() as db:
            mappings = [dict(r) for r in db.execute("SELECT * FROM mappings")]
        return [
            {
                **dict(row),
                "mappings": [m for m in mappings if m["invoice_id"] == row["id"]],
                "data": json.loads(row["data"]) if row["data"] else None,
                "metadata": json.loads(row["metadata"]),
                "revision": hashlib.sha256(
                    ((row["data"] or "") + row["metadata"]).encode()
                ).hexdigest(),
            }
            for row in rows
        ]

    def workflow_states(self):
        with self.db() as db:
            rows = db.execute(
                "SELECT entity_id,state FROM workflow_transitions ORDER BY id DESC LIMIT 100"
            ).fetchall()
        latest = {}
        for row in rows:
            latest.setdefault(row["entity_id"], row["state"])
        return latest
