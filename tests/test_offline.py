"""The core integration runs while all Python socket egress is disabled."""

import socket

from fastapi.testclient import TestClient
from tests_support import wait_for_review

from invoice_workspace.api import create_app


def test_network_disabled_core_flow(tmp_path, monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("Network access attempted during offline processing")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)
    monkeypatch.setattr(socket, "create_connection", denied)
    with TestClient(create_app(tmp_path)) as client:
        assert client.post("/api/demo").status_code == 201
        case = wait_for_review(client)["cases"][0]
        assert case["recorded"] == "4000"
        assert (
            client.post(
                f"/api/cases/{case['id']}/approval",
                json={"approved": True, "updated": case["updated"]},
            ).status_code
            == 200
        )
        assert client.get(f"/api/cases/{case['id']}/report").status_code == 200
