import json

from invoice_workspace.config import Settings
from invoice_workspace.demo import samples
from invoice_workspace.engine import process_case, process_one
from invoice_workspace.inference import ModelService
from invoice_workspace.store import Store
from invoice_workspace.workflow import Workflow


def prepare(tmp_path, settings=None):
    store = Store(tmp_path)
    settings = settings or Settings()
    for name, content in samples():
        store.enqueue(name, content)
    while process_one(store, settings=settings):
        pass
    return store, settings


def test_checkpoint_pauses_for_human_and_resumes_after_restart(tmp_path):
    store, settings = prepare(tmp_path)
    workflow = Workflow(store, settings, ModelService(settings))
    assert process_case(store, workflow, settings)
    with store.db() as db:
        job = dict(db.execute("SELECT * FROM case_jobs").fetchone())
        case = dict(db.execute("SELECT * FROM cases").fetchone())
    assert job["state"] == "awaiting_approval"
    assert json.loads(case["result"])["analysis_state"] == "awaiting_approval"
    config = {"configurable": {"thread_id": job["thread_id"]}}
    assert workflow.cases.get_state(config).next == ("human_decision",)
    workflow.close()
    recovered = Workflow(Store(tmp_path), settings, ModelService(settings))
    assert recovered.cases.get_state(config).next == ("human_decision",)
    recovered.resume_approval(job["thread_id"], "reviewed")
    assert not recovered.cases.get_state(config).next
    recovered.close()


def test_missing_record_triggers_new_case_and_revokes_approval(tmp_path):
    store, settings = prepare(tmp_path)
    with store.db() as db:
        old = dict(db.execute("SELECT * FROM cases").fetchone())
        db.execute("UPDATE cases SET approved=1")
    name, content = list(samples())[-1]
    data = json.loads(content)
    data["number"] = "DEL-NEW"
    data["lines"] = json.loads(list(samples())[0][1])["lines"][2:]
    data["total"] = "1000"
    store.enqueue("new.json", json.dumps(data).encode())
    process_one(store, settings=settings)
    with store.db() as db:
        case = dict(db.execute("SELECT * FROM cases").fetchone())
    assert not case["approved"]
    assert case["fingerprint"] != old["fingerprint"]
    assert json.loads(case["result"])["status"] == "matched"


def test_content_deduplication_and_running_job_recovery(tmp_path):
    store = Store(tmp_path)
    name, content = next(samples())
    first = store.enqueue(name, content)
    assert store.enqueue(name, content) == first
    with store.db() as db:
        db.execute("UPDATE jobs SET state='running',attempts=1")
    store = Store(tmp_path)
    from invoice_workspace.ownership import Ownership

    ownership = Ownership(store).acquire()
    ownership.release()
    with store.db() as db:
        assert db.execute("SELECT state FROM jobs").fetchone()["state"] == "queued"
    assert process_one(store)
    assert len(store.documents()) == 1


def test_invalid_input_waits_for_correction_without_retry_storm(tmp_path):
    store = Store(tmp_path)
    store.enqueue("bad.json", b"{invalid")
    process_one(store)
    assert not process_one(store)
    assert store.documents()[0]["state"] == "needs_input"
    with store.db() as db:
        assert db.execute("SELECT attempts FROM jobs").fetchone()["attempts"] == 1


class FakeModel:
    def __init__(self, invalid=False):
        self.calls = 0
        self.invalid = invalid

    def generate(self, messages, **kwargs):
        self.calls += 1
        if self.calls == 1:
            payload = json.loads(messages[1]["content"])
            case = payload["evidence"]["case"]
            doc_id = case["document_ids"][0]
            self.doc_id = doc_id
            return json.dumps(
                {
                    "explanation": "Delivery records do not support all billed units.",
                    "citations": [
                        {
                            "document_id": "invented" if self.invalid else doc_id,
                            "page": 1,
                        }
                    ],
                    "missing_records": ["Delivery records"],
                    "tool": "none",
                    "query": "",
                }
            ), {}
        return json.dumps(
            {
                "supported": True,
                "reason": "Explanation follows from supplied facts.",
                "citations": [{"document_id": self.doc_id, "page": 1}],
            }
        ), {}


def test_invalid_model_citations_are_withheld(tmp_path):
    settings = Settings(backend="llama_cpp")
    store, _ = prepare(tmp_path, settings)
    service = FakeModel(invalid=True)
    workflow = Workflow(store, settings, service)
    assert process_case(store, workflow, settings)
    with store.db() as db:
        result = json.loads(db.execute("SELECT result FROM cases").fetchone()["result"])
    assert result["investigation"]["verification_failed"]
    assert not result["agent_review"]["performed"]
    assert service.calls == 1
    workflow.close()


def test_transient_retry_backoff_is_persisted_and_exhaustion_is_terminal(tmp_path):
    import time

    from invoice_workspace.config import Settings
    from invoice_workspace.engine import process_one

    class Failure:
        def extract(self, *args):
            raise TimeoutError("simulated inference deadline")

    store = Store(tmp_path)
    name, content = next(samples())
    store.enqueue(name, content)
    for attempt in range(3):
        assert process_one(store, Failure(), Settings())
        with store.db() as db:
            job = dict(db.execute("SELECT * FROM jobs").fetchone())
        assert job["attempts"] == attempt + 1
        if attempt < 2:
            assert job["state"] == "queued" and job["available_at"] > time.time()
            assert not process_one(store, Failure(), Settings())
            with store.db() as db:
                db.execute("UPDATE jobs SET available_at=0")
    assert job["state"] == "failed"
    assert store.documents()[0]["state"] == "failed"


def test_single_and_multi_agent_modes_share_financial_checks(tmp_path):
    outputs = []
    for mode in ["single_agent", "multi_agent"]:
        settings = Settings(backend="llama_cpp", mode=mode)
        store, _ = prepare(tmp_path / mode, settings)
        model = FakeModel()
        workflow = Workflow(store, settings, model)
        process_case(store, workflow, settings)
        with store.db() as db:
            result = json.loads(db.execute("SELECT result FROM cases").fetchone()[0])
        assert result["analysis_state"] == "awaiting_approval"
        assert result["agent_review"]["performed"] == (mode == "multi_agent")
        assert model.calls == (2 if mode == "multi_agent" else 1)
        outputs.append(
            (
                result["billed"],
                result["recorded"],
                [f["code"] for f in result["findings"]],
            )
        )
        workflow.close()
    assert outputs[0] == outputs[1]


def test_available_document_cannot_be_listed_as_missing(tmp_path):
    class WrongMissingRecord(FakeModel):
        def generate(self, messages, **kwargs):
            output, usage = super().generate(messages, **kwargs)
            value = json.loads(output)
            value["missing_records"] = ["DEL-0916"]
            return json.dumps(value), usage

    settings = Settings(backend="llama_cpp", mode="multi_agent")
    store, _ = prepare(tmp_path, settings)
    model = WrongMissingRecord()
    workflow = Workflow(store, settings, model)
    process_case(store, workflow, settings)
    with store.db() as db:
        result = json.loads(db.execute("SELECT result FROM cases").fetchone()[0])
    assert result["investigation"]["verification_failed"]
    assert "available document" in result["investigation"]["verification_issues"][0]
    assert model.calls == 1
    workflow.close()
