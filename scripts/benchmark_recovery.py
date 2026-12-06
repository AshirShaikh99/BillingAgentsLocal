"""Exercise persisted recovery after an actual abrupt worker-process exit."""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from invoice_workspace.config import Settings
from invoice_workspace.demo import samples
from invoice_workspace.engine import process_case, process_one
from invoice_workspace.inference import ModelService
from invoice_workspace.store import Store
from invoice_workspace.workflow import Workflow

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        store = Store(root)
        for name, content in samples():
            store.enqueue(name, content)
        # Exit without normal shutdown after a committed running-state transition.
        code = "from invoice_workspace.store import Store; import os,sys; s=Store(sys.argv[1]);\nwith s.db() as db: db.execute(\"UPDATE jobs SET state='running',attempts=1 WHERE id=(SELECT id FROM jobs LIMIT 1)\")\nos._exit(17)"
        crash = subprocess.run([sys.executable, "-c", code, root])
        start = time.perf_counter()
        recovered = Store(root)
        from invoice_workspace.ownership import Ownership

        ownership = Ownership(recovered).acquire()
        settings = Settings(mode="rules")
        workflow = Workflow(recovered, settings, ModelService(settings))
        while process_one(recovered, workflow, settings):
            pass
        while process_case(recovered, workflow, settings):
            pass
        with recovered.db() as db:
            job = dict(db.execute("SELECT * FROM case_jobs").fetchone())
            result = json.loads(
                db.execute("SELECT result FROM cases").fetchone()["result"]
            )
        config = {"configurable": {"thread_id": job["thread_id"]}}
        paused = workflow.cases.get_state(config).next == ("human_decision",)
        workflow.close()
        ownership.release()
        resumed = Workflow(Store(root), settings, ModelService(settings))
        persisted = resumed.cases.get_state(config).next == ("human_decision",)
        resumed.resume_approval(job["thread_id"], "recovery-benchmark-human")
        finished = not resumed.cases.get_state(config).next
        resumed.close()
        report = {
            "crash_exit_code": crash.returncode,
            "recovery_seconds": time.perf_counter() - start,
            "ready_documents": sum(
                d["state"] == "ready" for d in recovered.documents()
            ),
            "billed": result["billed"],
            "recorded": result["recorded"],
            "approval_checkpoint_paused": paused,
            "pause_survived_restart": persisted,
            "approved_checkpoint_resumed": finished,
            "passed": crash.returncode == 17
            and paused
            and persisted
            and finished
            and result["recorded"] == "4000",
            "limitations": "Synthetic structured records, no in-flight OCR or hardware inference. Measures durable database and LangGraph recovery, not real model crash robustness.",
        }
        target = Path("benchmarks/results/recovery.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
