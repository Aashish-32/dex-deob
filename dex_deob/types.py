"""Shared data structures passed between pipeline stages.

Keeping these in one module avoids circular imports between the context engine,
the LLM client, and the re-assembler, all of which need to agree on what a
"rename" and a "context slice" look like.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class IdentifierKind(str, Enum):
    CLASS = "class"
    METHOD = "method"
    FIELD = "field"
    PARAM = "param"
    LOCAL = "local"


@dataclass(frozen=True)
class Identifier:
    """An obfuscated name we want to recover, scoped to where it lives.

    ``qualifier`` is the owning class (and method, for locals/params) so that
    two unrelated ``a`` fields in different classes never collide when we apply
    the rename map.
    """
    kind: IdentifierKind
    name: str                 # obfuscated name as it appears in the skeleton, e.g. "a"
    qualifier: str = ""       # e.g. "com.x.NetworkManager" or "NetworkManager#b"
    private: bool = False      # true for `private` members — safe to rename per-class

    @property
    def key(self) -> str:
        return f"{self.qualifier}::{self.name}" if self.qualifier else self.name


@dataclass
class Rename:
    """One proposed recovery: old identifier -> new name, with a confidence."""
    identifier: Identifier
    new_name: str
    confidence: float = 0.0
    rationale: str = ""       # optional model explanation, for debugging


@dataclass
class ContextSlice:
    """Everything the LLM is allowed to see for a single target class.

    This is the heart of the "AST-guided context injection" contribution: a
    deliberately small, high-signal prompt instead of the whole codebase.
    """
    target_class: str                         # obfuscated FQN, e.g. "com.x.a"
    source: str                               # the target class's own Java source
    caller_signatures: list[str] = field(default_factory=list)
    callee_signatures: list[str] = field(default_factory=list)
    caller_call_sites: list[str] = field(default_factory=list)  # lines where callers USE this class
    sdk_anchors: list[str] = field(default_factory=list)   # non-renamable framework refs
    identifiers: list[Identifier] = field(default_factory=list)  # what we ask to rename


@dataclass
class ClassResult:
    """The Phase 2 outcome for one class."""
    target_class: str
    renames: list[Rename] = field(default_factory=list)
    error: str | None = None


@dataclass
class EvalReport:
    """Aggregated evaluation output (slide 7 metrics)."""
    semantic_similarity: float = 0.0      # mean cos sim of recovered identifiers
    recompilability_rate: float = 0.0     # fraction of files still passing javac
    n_identifiers: int = 0
    n_files: int = 0
    per_setup: dict[str, dict] = field(default_factory=dict)  # B0..B3 breakdown
