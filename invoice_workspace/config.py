from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .policy import ReconciliationPolicy


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_context_characters: int = Field(default=48000, ge=4096, le=2000000)
    policy: ReconciliationPolicy = Field(default_factory=ReconciliationPolicy)
    voice_model: str | None = None
    piper_model: str | None = None
    backend: Literal["none", "mlx", "llama_cpp"] = "none"
    model: str = ""
    model_url: str = "http://127.0.0.1:8080/v1"
    structured_outputs: bool = True
    low_memory: bool = True
    ocr_device: Literal["cpu", "auto", "cuda", "mps"] = "cpu"
    ocr_threads: int = Field(default=2, ge=1, le=128)
    ocr_timeout: int = Field(default=180, ge=10, le=7200)
    ocr: bool = False
    ocr_artifacts: str | None = None
    matcher_path: str | None = None
    max_calls: int = Field(default=5, ge=1, le=64)
    max_tokens: int = Field(default=2048, ge=128, le=65536)
    job_timeout: int = Field(default=300, ge=30, le=7200)
    inference_timeout: int = Field(default=90, ge=5, le=3600)
    mode: Literal["multi_agent", "single_agent", "rules"] = "single_agent"

    @field_validator("model_url")
    @classmethod
    def local_url(cls, value):
        parsed = urlparse(value)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "Model service must use plain HTTP on loopback, without credentials or query parameters"
            )
        return value.rstrip("/")

    @field_validator("model")
    @classmethod
    def model_path(cls, value):
        # MLX loading itself additionally requires an existing local directory.
        return value

    @classmethod
    def load(cls, path=None):
        return (
            cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
            if path
            else cls()
        )
