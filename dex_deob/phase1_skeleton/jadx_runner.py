"""Phase 1 — Skeleton extraction.

Thin, deterministic wrapper around the JADX CLI. JADX does the heavy lifting of
turning DEX bytecode into syntactically valid Java; we add no intelligence here,
which is exactly the SK2Decompile contrast on slide 3 (Phase 1 is deterministic,
no training).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class JadxError(RuntimeError):
    """Raised when JADX is missing or exits non-zero."""


class JadxRunner:
    def __init__(self, jadx_bin: str = "jadx", verbose: bool = False) -> None:
        self.jadx_bin = jadx_bin
        self.verbose = verbose

    def _resolve(self) -> str:
        found = shutil.which(self.jadx_bin)
        if not found:
            raise JadxError(
                f"JADX not found (looked for {self.jadx_bin!r} on PATH). "
                "Install from https://github.com/skylot/jadx and/or set JADX_BIN."
            )
        return found

    def decompile(self, input_path: Path, out_dir: Path) -> Path:
        """Decompile ``input_path`` (.apk/.jar/.dex) into Java under ``out_dir``.

        Returns the directory containing the generated ``.java`` sources.
        """
        jadx = self._resolve()
        input_path = Path(input_path)
        if not input_path.exists():
            raise JadxError(f"Input not found: {input_path}")

        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            jadx,
            "--no-res",
            "--show-bad-code",   # keep partially-decompiled methods rather than dropping them
            # Keep R8's names exactly as they are. JADX otherwise renames things to
            # avoid collisions (package `y` -> `p080y`, field `a` -> `f1a`), and those
            # names no longer match R8's mapping.txt, which breaks ground truth.
            "--rename-flags", "none",
            # Don't restore names from Kotlin metadata / intrinsics. R8 leaves that
            # metadata in the APK, so JADX would otherwise write ORIGINAL names into
            # the "obfuscated" skeleton and leak the answer to the model.
            "--use-kotlin-methods-for-var-names", "disable",
            "-Pkotlin-metadata.class-alias=no",
            "-Pkotlin-metadata.method-args=no",
            "-Pkotlin-metadata.fields=no",
            "-Pkotlin-metadata.companion=no",
            "-Pkotlin-metadata.to-string=no",
            "-Pkotlin-metadata.getters=no",
            "-d", str(out_dir),
            str(input_path),
        ]
        if self.verbose:
            print("[phase1] $", " ".join(cmd))

        proc = subprocess.run(cmd, capture_output=True, text=True)
        # JADX frequently returns non-zero on partial failures while still
        # producing usable output, so we only hard-fail when nothing came out.
        sources = out_dir / "sources"
        java_files = list(sources.rglob("*.java")) if sources.exists() else list(out_dir.rglob("*.java"))
        if not java_files:
            raise JadxError(
                f"JADX produced no .java files (exit {proc.returncode}).\n{proc.stderr[:2000]}"
            )
        if self.verbose:
            print(f"[phase1] decompiled {len(java_files)} .java files")
        return sources if sources.exists() else out_dir


def decompile(input_path: Path, out_dir: Path, jadx_bin: str = "jadx", verbose: bool = False) -> Path:
    """Convenience wrapper."""
    return JadxRunner(jadx_bin=jadx_bin, verbose=verbose).decompile(input_path, out_dir)
