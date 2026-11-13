"""Compute recompilability offline from the renames an ablation run saved.

The GPU runs can skip compile checks (run_final_eval.ps1 -NoRecompile) because
every run saves its proposed renames (renames_<setup>[_r<k>].json). This tool
replays each one on the run's decompiled skeleton with the same re-assembler and
the same batch javac check, so the numbers are identical to in-run compiles —
but no GPU time is spent waiting on javac. The original tree is compiled once
and reused for every run.

Writes <run_dir>/recompile.json: one entry per saved run with raw
recompilability, recompilability after the compiler safety net, and the number
of renames the safety net rolled back.

Example:
    python tools/recompile_from_renames.py --run %TEMP%/final_eval/aegis__qwen2_5-coder_32b \
        --classpath "%LOCALAPPDATA%/Android/Sdk/platforms/android-36/android.jar;@%TEMP%/aegis_ds_libs.txt"
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.reassembly.renamer import Renamer
from dex_deob.types import Identifier, IdentifierKind, Rename
from dex_deob.validation.compiler import batch_compile, resolve_classpath


def load_renames(path: Path) -> list[Rename]:
    return [Rename(Identifier(IdentifierKind(r["kind"]), r["old"], r["class"]), r["new"], r["confidence"])
            for r in json.loads(path.read_text(encoding="utf-8"))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="an ablation output dir (has skeleton/ and renames_*.json)")
    ap.add_argument("--classpath", required=True)
    ap.add_argument("--javac", default="javac")
    ap.add_argument("--only", help="comma-separated run tags to process, e.g. B1_r2,B2_r2,B3_r2")
    ap.add_argument("--out-name", default="recompile.json", dest="out_name",
                    help="output file in the run dir (keep an earlier recompile.json, e.g. when "
                         "re-running against a different classpath)")
    args = ap.parse_args()

    run = Path(args.run)
    skel = run / "skeleton" / "sources"
    if not skel.exists():
        skel = run / "skeleton"
    cp = resolve_classpath(args.classpath)

    t = time.time()
    baseline = batch_compile(skel, cp, args.javac)
    files, bad = baseline
    ok_before = len(files) - len(bad)
    print(f"baseline: {ok_before}/{len(files)} decompiled files compile ({time.time() - t:.0f}s)", flush=True)

    results = []
    work = Path(tempfile.mkdtemp(prefix="dexdeob-recompile-"))
    only = set(args.only.split(",")) if args.only else None
    for rf in sorted(run.glob("renames_B*.json")):
        tag = rf.stem.removeprefix("renames_")
        if only and tag not in only:
            continue
        renames = load_renames(rf)
        t = time.time()

        raw_dir = work / f"{tag}_raw"
        Renamer().apply(skel, raw_dir, renames)
        af, abad = batch_compile(raw_dir, cp, args.javac)
        raw_ok = len(af) - len(abad)

        ver_dir = work / f"{tag}_verified"
        _, dropped = Renamer().apply_verified(skel, ver_dir, renames, args.classpath, args.javac, baseline=baseline)
        vf, vbad = batch_compile(ver_dir, cp, args.javac)
        ver_ok = len(vf) - len(vbad)

        entry = {
            "run": tag, "renames": len(renames),
            "files_compiling_before": ok_before,
            "files_compiling_after_raw": raw_ok,
            "recompilability_raw": round(min(raw_ok, ok_before) / ok_before, 4) if ok_before else 0.0,
            "files_compiling_after_verified": ver_ok,
            "recompilability_verified": round(min(ver_ok, ok_before) / ok_before, 4) if ok_before else 0.0,
            "renames_dropped_by_verify": len(dropped),
        }
        results.append(entry)
        print(f"{tag:8} raw {raw_ok}/{ok_before}  verified {ver_ok}/{ok_before}  "
              f"rolled back {len(dropped)}/{len(renames)}  ({time.time() - t:.0f}s)", flush=True)
        shutil.rmtree(raw_dir, ignore_errors=True)
        shutil.rmtree(ver_dir, ignore_errors=True)

    (run / args.out_name).write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {run / args.out_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
