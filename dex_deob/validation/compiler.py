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


_SENTINEL_SRC = 'package zzzz_dexdeob_sentinel;\nclass ZzzSentinel { int x = "not an int"; }\n'


def _run_javac(javac: str, files: list[Path], classpath: str | None, extra: list[str], sentinel: bool = False,
               sourcepath: Path | None = None):
    """Run javac once. With ``sentinel``, a tiny class containing a deliberate type
    error is appended as the LAST input; the returned ``complete`` flag says
    whether javac reported it, i.e. whether type-checking reached the end of the
    input. Exit codes alone can't tell (exit 4 is sometimes complete, sometimes not)."""
    out = Path(tempfile.mkdtemp(prefix="dexdeob-javac-"))
    args = ["-proc:none", "-nowarn", "-encoding", "UTF-8", "-Xmaxerrs", "1000000",
            *extra, "-implicit:none", "-d", out.as_posix()]
    if classpath:
        args += ["-cp", classpath.replace("\\", "/")]
    if sourcepath is not None:
        # Siblings outside this subset still resolve, so a file's result is the
        # same as in a whole-tree compile (verified on the TODO app: 21/21 and
        # 34/34 identical per-file results).
        args += ["-sourcepath", Path(sourcepath).as_posix()]
    args += [f.as_posix() for f in files]
    sentinel_file = None
    if sentinel:
        sentinel_file = (out / "sentinel" / "ZzzSentinel.java").resolve()
        sentinel_file.parent.mkdir()
        sentinel_file.write_text(_SENTINEL_SRC, encoding="utf-8")
        args.append(sentinel_file.as_posix())
    argfile = out / "args.txt"
    argfile.write_text("\n".join(f'"{a}"' for a in args), encoding="utf-8")
    # cwd=out: javac dumps javac.<date>.args into the working directory on an
    # abnormal exit; keep that out of the project.
    proc = subprocess.run([javac, f"@{argfile}"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(out))
    errors: dict[Path, list[str]] = {}
    for m in _ERROR_RE.finditer(proc.stdout + proc.stderr):
        errors.setdefault(Path(m.group(1)).resolve(), []).append(m.group(2))
    complete = True
    if sentinel_file is not None:
        complete = errors.pop(sentinel_file, None) is not None
    shutil.rmtree(out, ignore_errors=True)
    return proc.returncode, errors, complete


def batch_compile(root: Path, classpath: str | None = None, javac_bin: str = "javac",
                  chunk_size: int = 100, stats: dict | None = None) -> tuple[list[Path], set[Path]]:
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
    If javac still stops early (a decompiled file crashes its type-checker),
    falls back to chunks on -sourcepath and bisects to the crashing file(s),
    which count as not compiling; their paths go to stats["javac_crash_files"].
    """
    javac = _resolve_javac(javac_bin)
    root = Path(root).resolve()
    files = sorted(root.rglob("*.java"))
    if not files:
        return [], set()

    syntax_bad: set[Path] = set()
    remaining = list(files)
    for _ in range(5):
        _, errs, _ = _run_javac(javac, remaining, classpath, [])   # default policy: parse errors surface first
        new = {f for f, msgs in errs.items() if any(_SYNTAX_RE.search(m) for m in msgs)} & set(remaining)
        if not new:
            break
        syntax_bad |= new
        remaining = [f for f in remaining if f not in new]

    if not remaining:
        return files, syntax_bad
    code, errs, complete = _run_javac(javac, remaining, classpath, ["-XDshould-stop.ifError=FLOW"], sentinel=True)
    if complete:
        return files, syntax_bad | {f for f in remaining if f in errs}

    # Fast path didn't finish: some file crashes javac's type-checker (seen on
    # Aegis; more memory and other stop policies don't help). Fall back to
    # chunks with the whole tree on -sourcepath, bisecting any chunk that still
    # doesn't finish down to the crashing file(s), which count as not compiling.
    bad = set(syntax_bad)
    crashed: set[Path] = set()
    for i in range(0, len(remaining), chunk_size):
        b, c = _typecheck_isolating(javac, remaining[i:i + chunk_size], classpath, root)
        bad |= b
        crashed |= c
    if stats is not None:
        stats["javac_crash_files"] = sorted(str(f) for f in crashed)
    return files, bad


def _typecheck_isolating(javac: str, files: list[Path], classpath: str | None, root: Path):
    """Type-check ``files`` (siblings via -sourcepath). Returns (bad, crashed).
    If javac doesn't reach the sentinel, split in half and recurse; a single file
    that still stops javac is a crash file and counts as not compiling."""
    code, errs, complete = _run_javac(javac, files, classpath, ["-XDshould-stop.ifError=FLOW"],
                                      sentinel=True, sourcepath=root)
    if complete:
        return {f for f in files if f in errs}, set()
    if len(files) == 1:
        return set(files), set(files)
    mid = len(files) // 2
    b1, c1 = _typecheck_isolating(javac, files[:mid], classpath, root)
    b2, c2 = _typecheck_isolating(javac, files[mid:], classpath, root)
    return b1 | b2, c1 | c2
