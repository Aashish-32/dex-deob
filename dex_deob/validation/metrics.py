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
    predicted_to_truth: dict[str, str],
) -> float:
    """Mean cosine similarity between predicted names and ground-truth names.

    ``predicted_to_truth`` maps each recovered name to the real name from R8's
    mapping.txt. Returns 0.0 for an empty set.
    """
    if not predicted_to_truth:
        return 0.0
    sims: list[float] = []
    for predicted, truth in predicted_to_truth.items():
        if predicted == truth:
            sims.append(1.0)
            continue
        sims.append(_cosine(client.embed(predicted), client.embed(truth)))
    return sum(sims) / len(sims)


def _count_compiling(root: Path, classpath: str | None, javac_bin: str) -> int:
    return sum(1 for f in Path(root).rglob("*.java") if compile_check(f, classpath, javac_bin).ok)


def recompilability_rate(
    before_dir: Path,
    after_dir: Path,
    classpath: str | None = None,
    javac_bin: str = "javac",
) -> tuple[float, int, int]:
    """Return (rate, n_compiling_after, n_compiling_before).

    Counts how many files compile in each tree and reports the ratio, so renaming
    a public class (which also renames its file) does not break the pairing. The
    denominator is the number of files that compiled before renaming, so a rename
    can never be rewarded for breaking a file. Per-file attribution of *which*
    file broke is a planned refinement (see docs/STATUS.md).
    """
    baseline_ok = _count_compiling(before_dir, classpath, javac_bin)
    after_ok = _count_compiling(after_dir, classpath, javac_bin)
    rate = min(after_ok, baseline_ok) / baseline_ok if baseline_ok else 0.0
    return rate, after_ok, baseline_ok
