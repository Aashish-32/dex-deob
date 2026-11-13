"""Run configuration for the de-obfuscation pipeline.

A single ``Config`` object is threaded through every stage so that paths, the
chosen LLM, and ablation settings live in one place. Values resolve in this
order: explicit argument > environment variable > sensible default.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


# Which parts of the context engine are enabled. Maps onto the B0-B3 ablation
# from the proposal: B1 = neither, B2 = slicing only, B3 = slicing + anchors.
@dataclass
class ContextOptions:
    slice_ast: bool = True          # isolate target class + immediate call graph
    inject_sdk_anchors: bool = True  # add framework refs R8 cannot rename
    max_callers: int = 8            # cap neighbourhood size to control prompt length
    max_callees: int = 8
    # Skip decompiled files larger than this when indexing. In a real app, huge
    # files are R8-merged library/Compose residue (seen: an 11.5 MB file), not app
    # classes worth naming — and they make the extraction regexes backtrack badly.
    max_file_bytes: int = 80_000
    # Remove Kotlin @DebugMetadata / @SourceDebugExtension from what the model
    # sees. R8 leaves them in place and they spell out ORIGINAL class/method
    # names, which would let the model copy the answer instead of inferring it.
    strip_debug_metadata: bool = True
    # Java parser for identifier extraction: "treesitter" (error-tolerant;
    # survives Kotlin-mangled names in JADX output) or "javalang" (strict, Java 8).
    # On the real TODO app tree-sitter extracted members with 100% precision vs
    # 96.3% for javalang+regex fallback (40 false positives), and was faster.
    parser: str = "treesitter"


@dataclass
class LLMOptions:
    backend: str = "ollama"         # "ollama" | "openai" | "echo" (offline stub)
    # Best model in the evaluation (docs/RESULTS.md §9: +10 pts exact match over
    # qwen2.5-coder:32b on every class of 10 apps); needs a GPU to be practical.
    # For a small local model use --model llama3:8b --num-ctx 8192.
    model: str = "qwen3.6:27b"
    host: str = field(default_factory=lambda: os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    # OpenAI-compatible base URL (vLLM on Unity, or api.openai.com). Point this at
    # a tunnelled vLLM endpoint, e.g. http://localhost:8000/v1
    api_base: str = field(default_factory=lambda: os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    api_key: str | None = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY"))
    temperature: float = 0.0        # deterministic naming by default
    # Context window. Ollama defaults to 4096 and silently drops the START of a
    # longer prompt (the class source); real decompiled classes often exceed it.
    num_ctx: int = 32768
    # Per-request timeout. Generous: the first request after a server starts
    # also loads the model onto the GPU (~minutes for a 32B model), and a
    # timed-out request silently drops that class from the run.
    timeout_s: int = 600
    embed_model: str = "nomic-embed-text"  # for the similarity metric
    # Reasoning models: None = automatic (off for qwen3.x, see effective_think),
    # False = disable <think>, True = allow it.
    think: bool | None = None


def effective_think(opts: "LLMOptions") -> bool | None:
    """Thinking stays OFF for qwen3 / qwen3.5 / qwen3.6 unless asked for: their
    <think> phase conflicts with constrained-JSON decoding and multiplies latency.
    qwen3-coder has no thinking mode, so it is left alone."""
    if opts.think is not None:
        return opts.think
    import re
    return False if re.match(r"qwen3(\.\d+)?:", opts.model) else None


@dataclass
class Config:
    # --- Inputs / outputs ---
    input_path: Path | None = None
    out_dir: Path = Path("out")

    # --- External tool locations (fall back to PATH lookup if None) ---
    jadx_bin: str = field(default_factory=lambda: os.environ.get("JADX_BIN", "jadx"))
    javac_bin: str = field(default_factory=lambda: os.environ.get("JAVAC_BIN", "javac"))

    # --- Stage settings ---
    context: ContextOptions = field(default_factory=ContextOptions)
    llm: LLMOptions = field(default_factory=LLMOptions)

    # --- Behaviour ---
    confidence_threshold: float = 0.5  # drop renames the model is unsure about
    max_classes: int | None = None     # cap classes sent to the LLM (bound real-app runs)
    # javac classpath for the app's libraries (android.jar;@libs.txt). Needed for a
    # meaningful recompile check and for verify_compile.
    classpath: str | None = None
    # Compiler safety net: roll back the renames of any class whose file compiled
    # before renaming but not after (needs classpath).
    verify_compile: bool = False
    verbose: bool = False
    # Start over instead of resuming from work/progress.jsonl (see Pipeline.run).
    fresh: bool = False

    def __post_init__(self) -> None:
        if self.input_path is not None:
            self.input_path = Path(self.input_path)
        self.out_dir = Path(self.out_dir)

    # Directory where Phase 1 writes decompiled Java.
    @property
    def skeleton_dir(self) -> Path:
        return self.out_dir / "skeleton"

    # Directory where re-assembly writes renamed Java.
    @property
    def skin_dir(self) -> Path:
        return self.out_dir / "skin"

    # Where intermediate artifacts (slices, prompts, raw LLM output) land.
    @property
    def work_dir(self) -> Path:
        return self.out_dir / "work"
