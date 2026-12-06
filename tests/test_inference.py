import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from invoice_workspace.config import Settings
from invoice_workspace.inference import Cancelled, ModelService, parse_json


class Server(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["stream"] is True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for token in ('{"answer":', '"local"}'):
            chunk = {"choices": [{"delta": {"content": token}}]}
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


def test_llama_http_streaming_uses_real_loopback_protocol():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        settings = Settings(
            backend="llama_cpp", model_url=f"http://127.0.0.1:{server.server_port}/v1"
        )
        pieces = []
        text, usage = ModelService(settings).generate(
            [{"role": "user", "content": "test"}], on_token=pieces.append
        )
        assert parse_json(text) == {"answer": "local"}
        assert len(pieces) == 2
        with pytest.raises(Cancelled):
            ModelService(settings).generate([], cancelled=lambda: True)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_remote_model_configuration_is_rejected():
    with pytest.raises(ValueError):
        Settings(model_url="https://cloud.example/v1")
    with pytest.raises(ValueError):
        Settings(model_url="http://127.0.0.1@cloud.example/v1")
    with pytest.raises(ValueError):
        parse_json('{"a":1} extra commentary')


def test_missing_local_mlx_model_fails_without_download():
    service = ModelService(Settings(backend="mlx", model="/does/not/exist"))
    with pytest.raises(ValueError, match="existing local model"):
        service.generate([])
    assert service.process is None


def test_concurrent_shutdown_closes_model_handles_once():
    import time
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import Mock

    service = ModelService(Settings())
    process, pipe = Mock(), Mock()
    process.join.side_effect = lambda **kwargs: time.sleep(0.02)
    process.is_alive.return_value = False
    service.process, service.pipe = process, pipe
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(service.close) for _ in range(2)]
        for future in futures:
            future.result()
    process.terminate.assert_called_once()
    pipe.close.assert_called_once()
    assert service.process is None and service.pipe is None
