"""Skeleton-integrity check: does the renamed code still compile?

Decompiled Android code rarely compiles cleanly against a full classpath, so the
metric that matters (slide 7) is *relative*: of the files that compiled BEFORE
renaming, what fraction still compile AFTER. This module provides the per-file
javac check; the ratio is computed in :mod:`metrics`.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CompileResult:
    path: Path
    ok: bool
    diagnostics: str = ""


def _resolve_javac(javac_bin: str) -> str:
    found = shutil.which(javac_bin)
    if not found:
        raise FileNotFoundError(
            f"javac not found (looked for {javac_bin!r}). Install a JDK 17+ and/or set JAVAC_BIN."
        )
    return found


def compile_check(
    java_file: Path,
    classpath: str | None = None,
    javac_bin: str = "javac",
    out_dir: Path | None = None,
) -> CompileResult:
    """Attempt to compile a single ``.java`` file. ``-proc:none`` and a throwaway
    output dir keep it side-effect free. Compilation failing is expected and
    informative, not an error here."""
    javac = _resolve_javac(javac_bin)
    java_file = Path(java_file)
    out = out_dir or (java_file.parent / "_classes")
    out.mkdir(parents=True, exist_ok=True)

    cmd = [javac, "-proc:none", "-nowarn", "-d", str(out)]
    if classpath:
        cmd += ["-cp", classpath]
    cmd.append(str(java_file))

    proc = subprocess.run(cmd, capture_output=True, text=True)
    return CompileResult(path=java_file, ok=proc.returncode == 0, diagnostics=proc.stderr.strip())
