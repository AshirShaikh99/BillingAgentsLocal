import time


def wait_for_review(client):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        result = client.get("/api/workspace").json()
        if (
            result["cases"]
            and result["cases"][0].get("analysis_state") == "awaiting_approval"
        ):
            return result
        time.sleep(0.1)
    raise AssertionError(result)
