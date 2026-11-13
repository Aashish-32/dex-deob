"""LLM backends for Phase 2.

Model-agnostic by design (slide 6): the same prompt runs against a local
open-weight model through Ollama, a hosted API, or an offline ``echo`` stub used
for tests and for exercising the pipeline with no model installed.
"""

from __future__ import annotations

import json
from typing import Protocol

from ..config import LLMOptions, effective_think
from ..types import ClassResult, ContextSlice, Rename
from .prompt import SYSTEM_PROMPT, build_prompt
from .schema import IDENTIFIER_MAP_SCHEMA, parse_rename_response


class LLMClient(Protocol):
    def complete(self, system: str, user: str) -> str: ...
    def embed(self, text: str) -> list[float]: ...


class ModelUnavailable(RuntimeError):
    """The LLM server can't be reached or doesn't have the requested model."""


def check_model(opts: LLMOptions) -> None:
    """Fail fast, before hours of decompiling and naming, if the Ollama server is
    unreachable or lacks the model. Other backends are checked on first use."""
    if opts.backend != "ollama":
        return
    import requests

    try:
        tags = requests.get(f"{opts.host}/api/tags", timeout=15).json()
    except Exception as exc:  # noqa: BLE001 - any failure means "can't reach it"
        raise ModelUnavailable(
            f"Ollama is not reachable at {opts.host} ({exc}). Start it with `ollama serve`, "
            "or point OLLAMA_HOST at a tunnelled GPU server (docs/UNITY.md).") from exc
    names = {m.get("name", "") for m in tags.get("models", [])}
    wanted = {opts.model, opts.model if ":" in opts.model else f"{opts.model}:latest"}
    if not names & wanted:
        raise ModelUnavailable(
            f"Model {opts.model!r} is not on the Ollama server at {opts.host} "
            f"(available: {', '.join(sorted(names)) or 'none'}). Pull it with `ollama pull {opts.model}` "
            "(qwen3.6:27b is ~17 GB and needs a GPU to be practical), or use a smaller "
            "local model: --model llama3:8b --num-ctx 8192.")


# --------------------------------------------------------------------------
class OllamaClient:
    """Local inference via the Ollama HTTP API."""

    def __init__(self, opts: LLMOptions) -> None:
        self.opts = opts

    def complete(self, system: str, user: str) -> str:
        import requests

        # Disable reasoning for thinking models (e.g. qwen3): their <think> phase
        # conflicts with constrained-JSON decoding and collapses recall. We set
        # both the Ollama `think` flag (newer servers) and qwen3's `/no_think`
        # prompt switch (works regardless of server version).
        think = effective_think(self.opts)
        if think is False:
            user = user + "\n/no_think"

        payload = {
            "model": self.opts.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": IDENTIFIER_MAP_SCHEMA,  # constrained decoding
            "stream": False,
            "options": {"temperature": self.opts.temperature, "num_ctx": self.opts.num_ctx},
        }
        if think is not None:
            payload["think"] = think

        resp = requests.post(f"{self.opts.host}/api/chat", json=payload, timeout=self.opts.timeout_s)
        resp.raise_for_status()
        return resp.json()["message"]["content"]

    def embed(self, text: str) -> list[float]:
        import requests

        resp = requests.post(
            f"{self.opts.host}/api/embeddings",
            json={"model": self.opts.embed_model, "prompt": text},
            timeout=self.opts.timeout_s,
        )
        resp.raise_for_status()
        return resp.json()["embedding"]


# --------------------------------------------------------------------------
class EchoClient:
    """Offline stub: proposes ``kind + index`` names so the pipeline runs end to
    end with no model. Deterministic, useful for tests and smoke runs."""

    def __init__(self, opts: LLMOptions) -> None:
        self.opts = opts

    def complete(self, system: str, user: str) -> str:
        # Parse the "Identifiers to recover" block back out of the prompt and
        # emit a trivial but schema-valid renaming.
        renames = []
        counter: dict[str, int] = {}
        for line in user.splitlines():
            line = line.strip()
            if line.startswith("- ") and ":" in line:
                kind, _, name = line[2:].partition(":")
                kind, name = kind.strip(), name.strip()
                counter[kind] = counter.get(kind, 0) + 1
                renames.append({"old": name, "new": f"{kind}{counter[kind]}", "confidence": 0.5})
        return json.dumps({"renames": renames})

    def embed(self, text: str) -> list[float]:
        # Cheap bag-of-chars vector; good enough for offline metric wiring.
        vec = [0.0] * 32
        for ch in text:
            vec[ord(ch) % 32] += 1.0
        return vec


class OpenAIClient:
    """OpenAI-compatible Chat Completions backend.

    Works against api.openai.com and, more usefully here, a **vLLM** server on an
    HPC node (e.g. Unity) serving a 30–70B model — point `api_base` at the tunnelled
    endpoint (http://localhost:8000/v1). JSON is requested via `response_format`,
    which both OpenAI and recent vLLM honour for schema-constrained output.
    """

    def __init__(self, opts: LLMOptions) -> None:
        self.opts = opts

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.opts.api_key}"} if self.opts.api_key else {}

    def complete(self, system: str, user: str) -> str:
        import requests

        if effective_think(self.opts) is False:
            user = user + "\n/no_think"
        body = {
            "model": self.opts.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.opts.temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "identifier_map", "schema": IDENTIFIER_MAP_SCHEMA, "strict": True},
            },
        }
        resp = requests.post(
            f"{self.opts.api_base.rstrip('/')}/chat/completions",
            json=body, headers=self._headers(), timeout=self.opts.timeout_s,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def embed(self, text: str) -> list[float]:
        import requests

        resp = requests.post(
            f"{self.opts.api_base.rstrip('/')}/embeddings",
            json={"model": self.opts.embed_model, "input": text},
            headers=self._headers(), timeout=self.opts.timeout_s,
        )
        resp.raise_for_status()
        return resp.json()["data"][0]["embedding"]


def build_client(opts: LLMOptions) -> LLMClient:
    backend = opts.backend.lower()
    if backend == "ollama":
        return OllamaClient(opts)
    if backend == "echo":
        return EchoClient(opts)
    if backend == "openai":
        return OpenAIClient(opts)
    raise ValueError(f"Unknown LLM backend: {opts.backend!r}")


def recover_class(client: LLMClient, slice_: ContextSlice) -> ClassResult:
    """Run Phase 2 for a single class slice."""
    if not slice_.identifiers:
        return ClassResult(target_class=slice_.target_class, renames=[])
    try:
        raw = client.complete(SYSTEM_PROMPT, build_prompt(slice_))
        renames = parse_rename_response(raw, slice_.identifiers)
        return ClassResult(target_class=slice_.target_class, renames=renames)
    except Exception as exc:  # noqa: BLE001 - surface per-class failures, keep going
        return ClassResult(target_class=slice_.target_class, renames=[], error=str(exc))
