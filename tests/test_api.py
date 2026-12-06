import json
import time

from fastapi.testclient import TestClient

from invoice_workspace.api import create_app
from invoice_workspace.demo import samples


def wait_case(client):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        ws = client.get("/api/workspace").json()
        if ws["cases"] and ws["cases"][0].get("analysis_state") == "awaiting_approval":
            return ws
        time.sleep(0.1)
    raise AssertionError(ws)


def test_end_to_end_approval_correction_and_draft_gates(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        assert client.post("/api/demo").status_code == 201
        ws = wait_case(client)
        case = ws["cases"][0]
        ident = case["id"]
        assert client.get(f"/api/cases/{ident}/report").status_code == 409
        assert (
            client.post(
                f"/api/cases/{ident}/approval",
                json={"approved": True, "updated": "stale"},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/cases/{ident}/approval",
                json={"approved": True, "updated": case["updated"]},
            ).status_code
            == 200
        )
        exported = client.get(f"/api/cases/{ident}/report")
        assert exported.status_code == 200
        assert exported.json()["report_approved"]
        draft = client.post(f"/api/cases/{ident}/draft").json()
        assert client.get(f"/api/drafts/{draft['id']}/export").status_code == 409
        assert (
            client.put(
                f"/api/drafts/{draft['id']}",
                json={**{k: draft[k] for k in ("subject", "body")}, "approved": True},
            ).status_code
            == 200
        )
        assert client.get(f"/api/drafts/{draft['id']}/export").status_code == 200
        inv = next(d for d in ws["documents"] if d["id"] == ident)
        data = inv["data"]
        data["lines"][0]["unit_price"] = "251"
        assert client.put(f"/api/documents/{ident}", json=data).status_code == 200
        assert client.get(f"/api/cases/{ident}/report").status_code == 409
        assert client.get(f"/api/drafts/{draft['id']}/export").status_code == 409
        ws = wait_case(client)
        assert any(e["action"] == "extraction_corrected" for e in ws["events"])


def test_local_origin_and_import_validation(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/demo", headers={"Origin": "https://evil.example"}
            ).status_code
            == 403
        )
        assert (
            client.get("/api/workspace", headers={"Host": "evil.example"}).status_code
            == 403
        )
        assert (
            client.post("/api/documents", files={"file": ("bad.exe", b"x")}).status_code
            == 400
        )
        assert (
            client.post(
                "/api/documents", files={"file": ("bad.pdf", b"not pdf")}
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/documents", files={"file": ("empty.json", b"")}
            ).status_code
            == 400
        )
        name, content = next(samples())
        result = client.post(
            "/api/documents", files={"file": ("../../" + name, content)}
        )
        assert result.status_code == 201
        doc_id = result.json()["id"]
        assert client.get(f"/api/documents/{doc_id}/original").content == content
        assert client.get("/api/documents/not-found/original").status_code == 404


def test_manual_reference_bounds_are_enforced(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        name, content = next(samples())
        doc_id = client.post("/api/documents", files={"file": (name, content)}).json()[
            "id"
        ]
        data = json.loads(content)
        data["lines"][0]["page"] = 2
        assert client.put(f"/api/documents/{doc_id}", json=data).status_code == 422
        data["lines"][0]["page"] = 1
        data["lines"][0]["quantity"] = "NaN"
        assert client.put(f"/api/documents/{doc_id}", json=data).status_code == 422


def test_cancelled_jobs_can_be_retried(tmp_path):
    app = create_app(tmp_path)
    # No lifespan: keep worker stopped to make the queue transition deterministic.
    with TestClient(app) as client:
        result = client.post("/api/documents", files={"file": ("bad.json", b"broken")})
        doc_id = result.json()["id"]
        assert client.post(f"/api/documents/{doc_id}/cancel").status_code == 200
        assert client.post(f"/api/documents/{doc_id}/retry").status_code == 200
        assert client.post(f"/api/documents/{doc_id}/retry").status_code == 409


def test_explicit_rules_fallback_prepares_a_new_durable_approval_pause(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/demo")
        case = wait_case(client)["cases"][0]
        with app.state.store.db() as db:
            result = json.loads(db.execute("SELECT result FROM cases").fetchone()[0])
            result["analysis_state"] = "failed"
            result["analysis_error"] = "Local model output failed validation"
            db.execute("UPDATE cases SET result=?", (json.dumps(result),))
            db.execute("UPDATE case_jobs SET state='failed'")
        assert client.post(f"/api/cases/{case['id']}/use-rules").status_code == 200
        updated = client.get("/api/workspace").json()["cases"][0]
        assert updated["method"]["workflow"] == "rules"
        assert updated["fallback_reason"] == "Local model output failed validation"
        assert not updated["approved"]
        assert (
            client.post(
                f"/api/cases/{case['id']}/approval",
                json={"approved": True, "updated": updated["updated"]},
            ).status_code
            == 200
        )
        assert client.get(f"/api/cases/{case['id']}/report").status_code == 200


def test_local_configuration_can_be_updated_without_restarting(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/demo")
        wait_case(client)
        value = client.get("/api/settings").json()
        value.update(max_tokens=16384, max_context_characters=200000, mode="rules")
        assert client.put("/api/settings", json=value).status_code == 200
        assert client.get("/api/settings").json()["max_tokens"] == 16384
        assert wait_case(client)["cases"][0]["method"]["workflow"] == "rules"
        value["model_url"] = "https://external.example/v1"
        assert client.put("/api/settings", json=value).status_code == 422
        assert (
            client.get("/api/settings")
            .json()["model_url"]
            .startswith("http://127.0.0.1")
        )


def test_stale_provider_form_cannot_revert_a_new_policy(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/demo")
        wait_case(client)
        stale = client.get("/api/settings").json()
        policy = client.get("/api/policy").json()
        policy.update(version="2.0", tax_tolerance="0.02")
        assert client.put("/api/policy", json=policy).status_code == 200
        stale["max_tokens"] = 4096
        assert client.put("/api/settings", json=stale).status_code == 200
        assert client.get("/api/policy").json()["version"] == "2.0"


def test_questions_use_compact_decoding_and_validate_citations(tmp_path, monkeypatch):
    from invoice_workspace.config import Settings
    from invoice_workspace.inference import ModelService

    def generate(self, messages, **kwargs):
        schema = json.dumps(kwargs["response_schema"])
        assert "maxLength" not in schema and "maxItems" not in schema
        facts = json.loads(messages[1]["content"])["facts"]
        return json.dumps(
            {
                "answer": "The records support USD 4,000; the remaining USD 1,000 needs delivery evidence.",
                "citations": [{"document_id": facts["document_ids"][0], "page": 1}],
            }
        ), {}

    monkeypatch.setattr(ModelService, "generate", generate)
    with TestClient(
        create_app(tmp_path, settings=Settings(backend="llama_cpp", mode="rules"))
    ) as client:
        client.post("/api/demo")
        case = wait_case(client)["cases"][0]
        answer = client.post(
            f"/api/cases/{case['id']}/question", json={"question": "What is missing?"}
        )
        assert answer.status_code == 200
        assert answer.json()["method"] == "local_model"
        assert answer.json()["citations"][0]["number"]
