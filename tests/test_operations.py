import json
import subprocess
import sys

import pytest

from invoice_workspace.demo import samples
from invoice_workspace.ownership import Ownership, WorkspaceBusy
from invoice_workspace.store import Store


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "invoice_workspace.cli", *map(str, args)],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_cli_init_check_status_doctor_and_unapproved_export(tmp_path):
    root = tmp_path / "workspace"
    documents = tmp_path / "documents"
    documents.mkdir()
    for name, content in samples():
        (documents / name).write_bytes(content)
    result = cli("init", root, "--json")
    assert result.returncode == 0
    assert json.loads(result.stdout)["workspace"] == str(root)
    result = cli("check", documents, "--workspace", root, "--json")
    assert result.returncode == 2
    assert json.loads(result.stdout)["cases"][0]["recorded"] == "4000"
    status = cli("status", "--workspace", root, "--json")
    data = json.loads(status.stdout)
    assert len(data["cases"]) == 1
    assert "awaiting_documents" in data["workflow_states"].values()
    doctor = cli("doctor", "--workspace", root, "--json")
    assert doctor.returncode == 0
    assert json.loads(doctor.stdout)["storage_encrypted_by_application"] is False
    ident = data["cases"][0]["id"]
    export = cli(
        "export",
        "--workspace",
        root,
        "--case",
        ident,
        "--output",
        tmp_path / "exports",
        "--json",
    )
    assert export.returncode == 1
    assert "Approve" in json.loads(export.stdout)["error"]


def test_ownership_excludes_second_worker_and_read_only_status_does_not_requeue(
    tmp_path,
):
    first = Store(tmp_path)
    name, content = next(samples())
    first.enqueue(name, content)
    with Ownership(first):
        with first.db() as db:
            db.execute("UPDATE jobs SET state='running'")
        second = Store(tmp_path)
        with second.db() as db:
            assert db.execute("SELECT state FROM jobs").fetchone()[0] == "running"
        with pytest.raises(WorkspaceBusy):
            Ownership(second).acquire()
    with Ownership(second):
        with second.db() as db:
            assert db.execute("SELECT state FROM jobs").fetchone()[0] == "queued"


def test_migrations_are_repeatable_and_retained(tmp_path):
    for _ in range(3):
        store = Store(tmp_path)
    with store.db() as db:
        assert [
            r[0]
            for r in db.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ] == [1, 2]
        assert "available_at" in {r[1] for r in db.execute("PRAGMA table_info(jobs)")}


def test_resume_retries_extraction_only_after_ownership(tmp_path):
    from invoice_workspace.services import WorkspaceService

    service = WorkspaceService(tmp_path)
    name, content = next(samples())
    ident = service.ingest(name, content)
    with service.store.db() as db:
        db.execute("UPDATE jobs SET state='failed',attempts=3,error='timeout'")
        db.execute("UPDATE documents SET state='failed',error='timeout'")
    with Ownership(service.store):
        with pytest.raises(WorkspaceBusy):
            service.resume()
        assert service.status()["jobs"][0]["state"] == "failed"
    result = service.resume()
    assert next(d for d in result["documents"] if d["id"] == ident)["state"] == "ready"
    assert result["jobs"][0]["state"] == "complete"


@pytest.mark.parametrize("state", ["running", "queued"])
def test_recovery_exhausted_analysis_is_terminal_not_unrunnable_queue(tmp_path, state):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute(
            "INSERT INTO case_jobs(id,fingerprint,state,attempts,updated) VALUES ('case','hash',?,3,'now')",
            (state,),
        )
    with Ownership(store):
        with store.db() as db:
            row = db.execute("SELECT * FROM case_jobs").fetchone()
            assert row["state"] == "failed"
            assert "retry budget" in row["error"]


def test_watcher_deduplicates_and_reprocesses_updates_after_restart(tmp_path):
    import os
    import time

    from invoice_workspace.engine import Worker

    folder = tmp_path / "incoming"
    folder.mkdir()
    root = tmp_path / "workspace"
    name, content = next(samples())
    path = folder / name
    path.write_bytes(content)
    old = time.time() - 5
    os.utime(path, (old, old))
    first = Worker(Store(root), folder)
    first.scan()
    assert len(first.store.documents()) == 1
    second = Worker(Store(root), folder)
    second.scan()
    assert len(second.store.documents()) == 1
    data = json.loads(content)
    data["total"] = "5100"
    path.write_text(json.dumps(data))
    os.utime(path, (old - 10, old - 10))
    second.scan()
    assert len(second.store.documents()) == 2


def test_watcher_skips_linked_documents(tmp_path):
    from invoice_workspace.engine import Worker

    folder = tmp_path / "incoming"
    folder.mkdir()
    _, content = next(samples())
    outside = tmp_path / "outside.json"
    outside.write_bytes(content)
    try:
        (folder / "linked.json").symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"OS account cannot create symbolic links: {exc}")
    worker = Worker(Store(tmp_path / "workspace"), folder)
    worker.scan()
    assert worker.store.documents() == []


def test_watcher_rejects_invalid_content_once_until_changed(tmp_path):
    import os
    import time

    from invoice_workspace.engine import Worker

    folder = tmp_path / "incoming"
    folder.mkdir()
    source = folder / "invalid.pdf"
    source.write_bytes(b"not a PDF")
    stamp = time.time() - 10
    os.utime(source, (stamp, stamp))
    worker = Worker(Store(tmp_path / "workspace"), folder)
    for _ in range(3):
        worker.scan()
    with worker.store.db() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM events WHERE action='import_rejected'"
            ).fetchone()[0]
            == 1
        )
    source.write_bytes(b"updated invalid file")
    os.utime(source, (stamp - 1, stamp - 1))
    worker.scan()
    with worker.store.db() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM events WHERE action='import_rejected'"
            ).fetchone()[0]
            == 2
        )
