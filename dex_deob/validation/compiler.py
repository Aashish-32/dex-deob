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


_ERROR_RE = re.compile(r"^(.+?\.java):\d+: error: (.*)$", re.MULTILINE)
# javac messages that come from the PARSER (the file is not syntactically Java).
_SYNTAX_RE = re.compile(
    r"expected$|illegal start of|not a statement|unclosed |reached end of file|"
    r"illegal character|class, interface, enum, or record expected|orphaned "
)
_ABNORMAL = 4    # javac exit status for an internal abort


class IncompleteCompileError(RuntimeError):
    """javac aborted before type-checking every file, so 'no errors reported'
    would NOT mean 'compiles'. Raised instead of returning a misleading count."""


def _run_javac(javac: str, files: list[Path], classpath: str | None, extra: list[str]):
    out = Path(tempfile.mkdtemp(prefix="dexdeob-javac-"))
    args = ["-proc:none", "-nowarn", "-encoding", "UTF-8", "-Xmaxerrs", "1000000",
            *extra, "-implicit:none", "-d", out.as_posix()]
    if classpath:
        args += ["-cp", classpath.replace("\\", "/")]
    args += [f.as_posix() for f in files]
    argfile = out / "args.txt"
    argfile.write_text("\n".join(f'"{a}"' for a in args), encoding="utf-8")
    # cwd=out: javac dumps javac.<date>.args into the working directory on an
    # abnormal exit; keep that out of the project.
    proc = subprocess.run([javac, f"@{argfile}"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(out))
    shutil.rmtree(out, ignore_errors=True)
    errors: dict[Path, list[str]] = {}
    for m in _ERROR_RE.finditer(proc.stdout + proc.stderr):
        errors.setdefault(Path(m.group(1)).resolve(), []).append(m.group(2))
    return proc.returncode, errors


def batch_compile(root: Path, classpath: str | None = None, javac_bin: str = "javac") -> tuple[list[Path], set[Path]]:
    """Compile every ``.java`` under ``root`` and attribute errors to files.
    Returns ``(all_files, files_with_errors)``.

    One javac run over the whole tree instead of one per file: far faster on a
    real app, and each file resolves its sibling classes (the way SK2Decompile
    gives the C compiler the ground-truth headers).

    Two passes, because decompiled code is not always syntactically Java (e.g.
    Kotlin-mangled names like ``Text--4IGK_g``):
      1. find files with SYNTAX errors; they count as not compiling and are
         excluded — if left in, javac either stops after parsing (default) or
         aborts mid type-check (``-XDshould-stop.ifError=FLOW``), and every file
         it never reached would look like it compiled;
      2. type-check the rest with ``-XDshould-stop.ifError=FLOW`` so errors in
         one file don't stop javac from checking the others.
    Raises IncompleteCompileError if javac still aborts.
    """
    javac = _resolve_javac(javac_bin)
    root = Path(root).resolve()
    files = sorted(root.rglob("*.java"))
    if not files:
        return [], set()

    syntax_bad: set[Path] = set()
    remaining = list(files)
    for _ in range(5):
        _, errs = _run_javac(javac, remaining, classpath, [])     # default policy: parse errors surface first
        new = {f for f, msgs in errs.items() if any(_SYNTAX_RE.search(m) for m in msgs)} & set(remaining)
        if not new:
            break
        syntax_bad |= new
        remaining = [f for f in remaining if f not in new]

    code, errs = _run_javac(javac, remaining, classpath, ["-XDshould-stop.ifError=FLOW"]) if remaining else (0, {})
    if code == _ABNORMAL:
        raise IncompleteCompileError(
            f"javac aborted (exit {code}) while type-checking {len(remaining)} files under {root}; "
            "file-level compile results would be unreliable")
    bad = syntax_bad | {f for f in remaining if f in errs}
    return files, bad
