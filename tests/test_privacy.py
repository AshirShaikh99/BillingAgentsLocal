from fastapi.testclient import TestClient
from tests_support import wait_for_review

from invoice_workspace.api import create_app


def test_retention_protects_unreviewed_sources_and_clear_preserves_unmanaged_files(
    tmp_path,
):
    (tmp_path / "unmanaged.txt").write_text("keep me")
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/demo")
        wait_for_review(client)
        with client.app.state.store.db() as db:
            db.execute("UPDATE documents SET created='2000-01-01T00:00:00+00:00'")
        preview = client.get("/api/retention?days=1").json()
        assert preview["eligible"] == []
        assert preview["protected_unreviewed_documents"] == 3
        assert (
            client.post(
                "/api/workspace/clear",
                json={"confirmation": "wrong", "document_count": 3},
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/workspace/clear",
                json={"confirmation": "DELETE", "document_count": 3},
            ).status_code
            == 200
        )
        assert client.get("/api/workspace").json()["documents"] == []
        assert (tmp_path / "unmanaged.txt").read_text() == "keep me"
        with client.app.state.store.db() as db:
            assert (
                db.execute("SELECT count(*) FROM extraction_versions").fetchone()[0]
                == 0
            )
        # The worker remains usable after clearing managed data.
        assert client.post("/api/demo").status_code == 201
        assert wait_for_review(client)["cases"][0]["recorded"] == "4000"


def test_human_finding_disposition_retains_deterministic_evidence(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/demo")
        case = wait_for_review(client)["cases"][0]
        finding = case["findings"][0]
        response = client.post(
            f"/api/cases/{case['id']}/findings/{finding['id']}",
            json={
                "decision": "resolved",
                "note": "Reviewed with supplier; awaiting attachment",
                "updated": case["updated"],
            },
        )
        assert response.status_code == 200
        updated = client.get("/api/workspace").json()["cases"][0]
        resolved = next(f for f in updated["findings"] if f["id"] == finding["id"])
        assert resolved["category"] == "resolved_finding"
        assert resolved["original_category"] == "missing_supporting_evidence"
        assert resolved["refs"] and resolved["detail"] == finding["detail"]
        assert not updated["approved"]


def test_policy_changes_require_new_version_and_clear_approvals(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/demo")
        case = wait_for_review(client)["cases"][0]
        client.post(
            f"/api/cases/{case['id']}/approval",
            json={"approved": True, "updated": case["updated"]},
        )
        policy = client.get("/api/policy").json()
        policy["quantity_tolerance"] = "0.1"
        assert client.put("/api/policy", json=policy).status_code == 409
        policy["version"] = "1.1"
        assert client.put("/api/policy", json=policy).status_code == 200
        assert not client.get("/api/workspace").json()["cases"][0]["approved"]
