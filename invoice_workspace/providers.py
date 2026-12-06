"""Structural provider contract for the managed MLX and llama.cpp implementations."""

from typing import Callable, Protocol


class ModelProvider(Protocol):
    def generate(
        self,
        messages: list[dict],
        *,
        max_tokens: int | None = None,
        response_schema: dict | None = None,
        on_token: Callable[[str], None] = lambda _: None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> tuple[str, dict]: ...
    def close(self) -> None: ...
