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

import re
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


# Members the Kotlin compiler adds to the classes it generates for lambdas and
# coroutines (`Foo$load$1`): `invoke`, the coroutine state machine's `label` and
# `result`, `invokeSuspend`, `create`, and a flow collector's `emit`. Only excluded
# inside such a class: a developer's own `create()` or `result` field still counts.
KOTLIN_LAMBDA_MEMBERS = frozenset({"invoke", "invokeSuspend", "create", "label", "result", "emit"})
# Fields Kotlin adds for `object Foo` (INSTANCE) and `companion object` (Companion).
# Only excluded in Kotlin classes: a Java singleton's INSTANCE is the developer's.
KOTLIN_OBJECT_FIELDS = frozenset({"INSTANCE", "Companion"})
_ANONYMOUS_CLASS_RE = re.compile(r"\$\d+(?:\$|$)")


def is_compiler_generated(name: str, owner: str | None = None, kotlin: bool = False) -> bool:
    """True for names no human wrote.

    Always: names with `$` (`$stable`, `copy$default`, `access$get`, inner-class
    names like `Outer$1`), lambdas (`lambda-1`) and `<init>`. With context —
    ``owner``, the original name of the class the member belongs to, and
    ``kotlin``, whether that class came from a .kt file — also the members
    Kotlin generates: see ``KOTLIN_LAMBDA_MEMBERS`` and ``KOTLIN_OBJECT_FIELDS``.
    """
    if "$" in name or name.startswith("lambda-") or name.startswith("<"):
        return True
    if owner and name in KOTLIN_LAMBDA_MEMBERS and _ANONYMOUS_CLASS_RE.search(owner.rsplit(".", 1)[-1]):
        return True
    return kotlin and name in KOTLIN_OBJECT_FIELDS


def true_name(mapping, fqn: str, kind: str, old: str) -> tuple[str | None, bool]:
    """``(true simple name, compiler_generated)`` for one renamed identifier, or
    ``(None, False)`` when the mapping has no entry for it."""
    if kind == "class":
        truth = mapping.original_class(fqn)
        owner = None
    else:
        truth = mapping.original_member(fqn, old, kind if kind in ("field", "method") else None)
        owner = mapping.original_class(fqn)
    if not truth:
        return None, False
    simple = truth.rsplit(".", 1)[-1]
    kotlin = kind != "class" and mapping.is_kotlin(fqn)
    return simple, is_compiler_generated(simple, owner, kotlin)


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
        simple, generated = true_name(mapping, fqn, kind, old)
        if not simple:
            missing += 1
            continue
        if not include_synthetic and generated:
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
