"""Skeleton-integrity check: does the renamed code still compile?

Decompiled Android code rarely compiles cleanly against a full classpath, so the
metric that matters (slide 7) is *relative*: of the files that compiled BEFORE
renaming, what fraction still compile AFTER. This module provides the per-file
javac check; the ratio is computed in :mod:`metrics`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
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


def resolve_classpath(spec: str | None) -> str | None:
    """Classpath from a spec: a normal path-separated classpath, or ``@file`` with
    one jar/dir per line (e.g. the output of tools/print_classpath.gradle). Entries
    may be combined with the path separator: ``android.jar;@libs.txt``."""
    if not spec:
        return None
    entries: list[str] = []
    for part in spec.split(os.pathsep):
        part = part.strip()
        if part.startswith("@"):
            lines = Path(part[1:]).read_text(encoding="utf-8-sig").splitlines()
            entries.extend(l.strip() for l in lines if l.strip())
        elif part:
            entries.append(part)
    return os.pathsep.join(entries) or None


_ERROR_RE = re.compile(r"^(.+?\.java):\d+: error:", re.MULTILINE)


def batch_compile(root: Path, classpath: str | None = None, javac_bin: str = "javac") -> tuple[list[Path], set[Path]]:
    """Compile every ``.java`` under ``root`` in ONE javac run and attribute errors
    to files. Returns ``(all_files, files_with_errors)``.

    One run instead of one per file: it is far faster on a real app, and each
    file can resolve its sibling classes (the way SK2Decompile hands the C
    compiler the ground-truth headers). ``-XDshould-stop.ifError=FLOW`` keeps
    javac type-checking every file even after it finds errors in some, so one
    broken file doesn't hide the status of the rest. Arguments go through an
    @argfile to stay under the Windows command-line limit.
    """
    javac = _resolve_javac(javac_bin)
    root = Path(root).resolve()
    files = sorted(root.rglob("*.java"))
    if not files:
        return [], set()

    out = Path(tempfile.mkdtemp(prefix="dexdeob-javac-"))
    args = ["-proc:none", "-nowarn", "-encoding", "UTF-8", "-Xmaxerrs", "1000000",
            "-XDshould-stop.ifError=FLOW", "-implicit:none", "-d", out.as_posix()]
    if classpath:
        args += ["-cp", classpath.replace("\\", "/")]
    args += [f.as_posix() for f in files]
    argfile = out / "args.txt"
    argfile.write_text("\n".join(f'"{a}"' for a in args), encoding="utf-8")

    proc = subprocess.run([javac, f"@{argfile}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = {Path(m.group(1)).resolve() for m in _ERROR_RE.finditer(proc.stdout + proc.stderr)}
    shutil.rmtree(out, ignore_errors=True)
    return files, {f for f in files if f in bad}
