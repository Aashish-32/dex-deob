"""Evaluation metrics (slide 7).

METRIC 1 — Skin quality: identifier semantic similarity.
    sim = cos(embed(predicted), embed(original))
    An embedding model is used instead of exact match so near-synonyms
    (authToken vs userKey) still earn partial credit.

METRIC 2 — Skeleton integrity: re-compilability rate.
    Fraction of files that still pass javac, counted only over files that
    compiled before renaming, so a rename can never be rewarded for breaking code.
"""

from __future__ import annotations

from pathlib import Path

from ..phase2_skin.llm_client import LLMClient
from ..types import Rename
from .compiler import compile_check


def _cosine(a: list[float], b: list[float]) -> float:
    try:
        import numpy as np

        va, vb = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
        denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
        return float(va @ vb / denom) if denom else 0.0
    except ImportError:  # pragma: no cover
        num = sum(x * y for x, y in zip(a, b))
        da = sum(x * x for x in a) ** 0.5
        db = sum(y * y for y in b) ** 0.5
        return num / (da * db) if da and db else 0.0


def semantic_similarity(
    client: LLMClient,
    pairs: "list[tuple[str, str]] | dict[str, str]",
) -> float:
    """Mean cosine similarity between predicted names and ground-truth names.

    ``pairs`` is one ``(predicted, truth)`` per scored identifier, truth taken
    from R8's mapping.txt. (A dict keyed by predicted name is still accepted, but
    it collapses identifiers that were given the same predicted name — prefer
    the list.) Returns 0.0 for an empty set. Embeddings are cached per name.
    """
    items = list(pairs.items()) if isinstance(pairs, dict) else list(pairs)
    if not items:
        return 0.0
    cache: dict[str, list[float]] = {}

    def emb(name: str) -> list[float]:
        if name not in cache:
            cache[name] = client.embed(name)
        return cache[name]

    sims: list[float] = []
    for predicted, truth in items:
        if predicted == truth:
            sims.append(1.0)
            continue
        sims.append(_cosine(emb(predicted), emb(truth)))
    return sum(sims) / len(sims)


def _count_compiling(root: Path, classpath: str | None, javac_bin: str) -> int:
    return sum(1 for f in Path(root).rglob("*.java") if compile_check(f, classpath, javac_bin).ok)


def is_compiler_generated(name: str) -> bool:
    """True for names no human wrote: Kotlin/Compose synthetics (`$stable`,
    `copy$default`, `access$get`), inner-class names (`Outer$1`), lambdas."""
    return "$" in name or name.startswith("lambda-") or name.startswith("<")


def ground_truth_pairs(entries, mapping, *, include_synthetic: bool = False):
    """Resolve each proposed rename against R8's mapping.

    ``entries`` yields ``(obfuscated_class_fqn, kind, old_name, new_name)``.
    Returns ``(pairs, n_without_truth, n_synthetic)``: ``pairs`` holds one
    ``(predicted, true_simple_name)`` per identifier with a human-written true
    name. Compiler-generated truths are excluded unless ``include_synthetic`` —
    there is no meaningful name to recover for them.
    """
    pairs: list[tuple[str, str]] = []
    missing = synthetic = 0
    for fqn, kind, old, new in entries:
        if kind == "class":
            truth = mapping.original_class(fqn)
        else:
            truth = mapping.original_member(fqn, old, kind if kind in ("field", "method") else None)
        if not truth:
            missing += 1
            continue
        simple = truth.rsplit(".", 1)[-1]
        if not include_synthetic and is_compiler_generated(simple):
            synthetic += 1
            continue
        pairs.append((new, simple))
    return pairs, missing, synthetic


def recompilability_rate(
    before_dir: Path,
    after_dir: Path,
    classpath: str | None = None,
    javac_bin: str = "javac",
) -> tuple[float, int, int]:
    """Return (rate, n_compiling_after, n_compiling_before).

    Each tree is compiled in one javac run (see ``batch_compile``) with the given
    classpath; a file "compiles" if javac reports no errors in it. Counts are
    compared rather than paired by path, because renaming a public class renames
    its file. The denominator is the number of files that compiled before
    renaming, so a rename can never be rewarded for breaking a file.
    ``classpath`` accepts ``@file`` entries (see ``resolve_classpath``).
    """
    from .compiler import batch_compile, resolve_classpath

    cp = resolve_classpath(classpath)
    before_files, before_bad = batch_compile(before_dir, cp, javac_bin)
    after_files, after_bad = batch_compile(after_dir, cp, javac_bin)
    baseline_ok = len(before_files) - len(before_bad)
    after_ok = len(after_files) - len(after_bad)
    rate = min(after_ok, baseline_ok) / baseline_ok if baseline_ok else 0.0
    return rate, after_ok, baseline_ok
