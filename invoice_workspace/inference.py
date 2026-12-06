"""One shared, isolated model process; streaming, bounded local inference."""

import json
import multiprocessing as mp
import os
import tempfile
import threading
import time
from pathlib import Path

import httpx

from .config import Settings


class Cancelled(Exception):
    pass


def _mlx_process(pipe, model_path, cache_path):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["OUTLINES_CACHE_DIR"] = cache_path
    try:
        from mlx_lm import load, stream_generate
        from mlx_lm.sample_utils import make_sampler

        model, tokenizer = load(model_path)
        if not tokenizer.chat_template:
            raise ValueError(
                "This local model has no chat template. Download the instruct model's tokenizer and chat_template.jinja assets before using it."
            )
        pipe.send({"ready": True})
        while True:
            request = pipe.recv()
            if request is None:
                break
            prompt = tokenizer.apply_chat_template(
                request["messages"],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            usage = {}
            if request.get("response_schema"):
                import mlx.core as mx
                import outlines
                from outlines.types import JsonSchema

                generator = outlines.from_mlxlm(model, tokenizer)
                chunks = 0
                for piece in generator.stream(
                    prompt,
                    output_type=JsonSchema(request["response_schema"]),
                    max_tokens=request["max_tokens"],
                    sampler=make_sampler(temp=0),
                ):
                    pipe.send({"text": piece})
                    chunks += 1
                usage = {
                    "output_chunks": chunks,
                    "peak_memory_gb": float(mx.get_peak_memory()) / 1e9,
                    "decoding": "json_schema",
                }
            else:
                for chunk in stream_generate(
                    model,
                    tokenizer,
                    prompt,
                    max_tokens=request["max_tokens"],
                    sampler=make_sampler(temp=0),
                ):
                    pipe.send({"text": chunk.text})
                    usage = {
                        "prompt_tokens": chunk.prompt_tokens,
                        "generated_tokens": chunk.generation_tokens,
                        "peak_memory_gb": chunk.peak_memory,
                        "decoding": "unconstrained",
                    }
            pipe.send({"done": True, "usage": usage})
    except BaseException as exc:
        try:
            pipe.send({"error": str(exc)})
        except (BrokenPipeError, EOFError):
            pass
    finally:
        pipe.close()


class ModelService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.process = None
        self.pipe = None
        self.lock = threading.Lock()
        self.close_lock = threading.Lock()
        self.loaded = False
        self._decoder_cache = None

    def close(self):
        # Shutdown and the worker's finally block can both close the service.
        # Detach and close one set of handles under a dedicated lock.
        with self.close_lock:
            process, pipe = self.process, self.pipe
            cache, self._decoder_cache = self._decoder_cache, None
            self.pipe = self.process = None
            self.loaded = False
            try:
                if process:
                    process.terminate()
                    process.join(timeout=5)
                    if process.is_alive():
                        process.kill()
                        process.join(timeout=2)
            finally:
                try:
                    if pipe:
                        pipe.close()
                finally:
                    if cache:
                        cache.cleanup()

    def _start(self, deadline, cancelled):
        with self.close_lock:
            if self.process and self.process.is_alive() and self.loaded:
                return
        path = Path(self.settings.model).expanduser().resolve()
        if not self.settings.model or not path.is_dir():
            raise ValueError(
                "MLX requires an existing local model directory. Download the model before enabling offline inference."
            )
        self.close()
        ctx = mp.get_context("spawn")
        with self.close_lock:
            if cancelled():
                raise Cancelled("Cancelled before model startup")
            parent, child = ctx.Pipe()
            cache = None
            try:
                cache = tempfile.TemporaryDirectory(prefix="invoice-decoder-")
                process = ctx.Process(
                    target=_mlx_process,
                    args=(child, str(path), cache.name),
                    daemon=True,
                )
                process.start()
            except BaseException:
                parent.close()
                child.close()
                if cache:
                    cache.cleanup()
                raise
            child.close()
            self.pipe, self.process = parent, process
            self._decoder_cache = cache
        while time.monotonic() < deadline:
            if cancelled():
                raise Cancelled("Cancelled during model loading")
            if parent.poll(0.1):
                message = parent.recv()
                if message.get("error"):
                    raise RuntimeError(message["error"])
                if message.get("ready"):
                    with self.close_lock:
                        if self.process is not process:
                            raise Cancelled("Model closed during startup")
                        self.loaded = True
                    return
            if not process.is_alive():
                raise RuntimeError("MLX model process exited during loading")
        raise TimeoutError("Model loading exceeded inference timeout")

    def generate(
        self,
        messages,
        *,
        max_tokens=None,
        response_schema=None,
        on_token=lambda _: None,
        cancelled=lambda: False,
    ):
        if self.settings.backend == "none":
            raise RuntimeError("No local inference backend configured")
        if len(json.dumps(messages)) > self.settings.max_context_characters:
            raise ValueError(
                "Inference context exceeds the configured character budget"
            )
        limit = min(max_tokens or self.settings.max_tokens, self.settings.max_tokens)
        deadline = time.monotonic() + self.settings.inference_timeout
        pieces, usage = [], {}
        with self.lock:
            try:
                if self.settings.backend == "mlx":
                    self._start(deadline, cancelled)
                    with self.close_lock:
                        pipe, process = self.pipe, self.process
                        if pipe is None or process is None:
                            raise Cancelled("Model service was closed")
                    pipe.send(
                        {
                            "messages": messages,
                            "max_tokens": limit,
                            "response_schema": response_schema
                            if self.settings.structured_outputs
                            else None,
                        }
                    )
                    while time.monotonic() < deadline:
                        if cancelled():
                            raise Cancelled("Inference cancelled")
                        if pipe.poll(0.1):
                            chunk = pipe.recv()
                            if "error" in chunk:
                                raise RuntimeError(chunk["error"])
                            if chunk.get("done"):
                                usage = chunk["usage"]
                                break
                            text = chunk.get("text", "")
                            pieces.append(text)
                            on_token(text)
                        if not process.is_alive():
                            raise RuntimeError("MLX process exited unexpectedly")
                    else:
                        raise TimeoutError("Inference deadline exceeded")
                else:
                    timeout = httpx.Timeout(
                        connect=5,
                        read=min(10, self.settings.inference_timeout),
                        write=10,
                        pool=5,
                    )
                    with httpx.Client(
                        timeout=timeout, trust_env=False, follow_redirects=False
                    ) as client:
                        with client.stream(
                            "POST",
                            self.settings.model_url + "/chat/completions",
                            json={
                                "model": self.settings.model or "local",
                                "messages": messages,
                                "temperature": 0,
                                "max_tokens": limit,
                                "stream": True,
                                **(
                                    {
                                        "response_format": {
                                            "type": "json_object",
                                            "schema": response_schema,
                                        }
                                    }
                                    if response_schema
                                    and self.settings.structured_outputs
                                    else {}
                                ),
                            },
                        ) as response:
                            response.raise_for_status()
                            for line in response.iter_lines():
                                if cancelled():
                                    raise Cancelled("Inference cancelled")
                                if time.monotonic() > deadline:
                                    raise TimeoutError("Inference deadline exceeded")
                                if not line.startswith("data:"):
                                    continue
                                payload = line[5:].strip()
                                if payload == "[DONE]":
                                    break
                                chunk = json.loads(payload)
                                text = (
                                    (chunk.get("choices") or [{}])[0].get("delta") or {}
                                ).get("content") or ""
                                pieces.append(text)
                                on_token(text)
                                if len("".join(pieces)) > limit * 30:
                                    raise ValueError(
                                        "Backend exceeded output size budget"
                                    )
                                usage = chunk.get("usage") or usage
                return "".join(pieces), usage
            except BaseException:
                if self.settings.backend == "mlx":
                    self.close()
                raise


def parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    # Reject commentary or multiple JSON objects rather than guessing their meaning.
    return json.loads(text)


def structured_schema(model):
    """Compact wire schema; full Pydantic validation remains authoritative."""
    original = model.model_json_schema()
    definitions = original.get("$defs", {})

    def inline(node):
        if isinstance(node, list):
            return [inline(value) for value in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return inline(definitions[node["$ref"].rsplit("/", 1)[-1]])
        result = {
            key: inline(value)
            for key, value in node.items()
            if key
            not in {
                "$defs",
                "title",
                "default",
                "maxLength",
                "minLength",
                "maxItems",
                "minItems",
                "pattern",
                "minimum",
                "maximum",
                "exclusiveMinimum",
                "exclusiveMaximum",
            }
        }
        if model.__name__ == "Document" and "properties" in result:
            for key in ["bbox", "confidence", "original_text", "raw"]:
                result["properties"].pop(key, None)
            if "evidence" in result["properties"]:
                result["required"] = list(
                    dict.fromkeys(
                        result.get("required", []) + ["evidence", "page", "unit_price"]
                    )
                )
            if "required" in result:
                result["required"] = [
                    key for key in result["required"] if key in result["properties"]
                ]
        if "anyOf" in result:
            types = [
                value.get("type")
                for value in result["anyOf"]
                if isinstance(value, dict)
            ]
            if "number" in types and "string" in types:
                return {
                    "type": ["string", "null"] if "null" in types else "string",
                    "description": "Exact decimal value as a string",
                    # A small looping grammar rejects text such as "null" and
                    # "NaN" without expanding Pydantic's bounded digit patterns.
                    "pattern": r"^-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$",
                }
        return result

    result = inline(original)
    if model.__name__ == "Document":
        result["required"] = list(
            dict.fromkeys(result.get("required", []) + ["total", "total_evidence"])
        )
    return result
