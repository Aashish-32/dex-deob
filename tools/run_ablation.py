"""B0-B3 ablation harness (the evaluation from the proposal, slide 7).

Runs the de-obfuscation pipeline in four configurations on the same input and
tabulates the two metrics, so we can see whether AST slicing and SDK anchors
actually help:

    B0  Raw JADX            no renaming (baseline skeleton)
    B1  Naive LLM           class source only, no call graph, no anchors
    B2  + AST slicing       class + caller/callee signatures
    B3  + SDK anchors       full pipeline

JADX runs once; only the context given to the LLM changes between B1-B3.

Example:
    python tools/run_ablation.py --dex out/ds/classes.dex --mapping out/ds/mapping.txt \
        --out out/ablation --model llama3:8b --no-think
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.config import ContextOptions, LLMOptions
from dex_deob.context.ast_slicer import AstSlicer
from dex_deob.datasets.mapping import R8Mapping, parse_mapping
from dex_deob.phase1_skeleton.jadx_runner import JadxRunner
from dex_deob.phase2_skin.llm_client import build_client, recover_class
from dex_deob.reassembly.renamer import Renamer
from dex_deob.types import ClassResult, IdentifierKind
from dex_deob.validation.metrics import ground_truth_pairs, recompilability_rate, semantic_similarity

CONFIGS = {
    "B0": None,
    "B1": ContextOptions(slice_ast=False, inject_sdk_anchors=False),
    "B2": ContextOptions(slice_ast=True, inject_sdk_anchors=False),
    "B3": ContextOptions(slice_ast=True, inject_sdk_anchors=True),
}
DESC = {
    "B0": "Raw JADX (no renaming)",
    "B1": "Naive LLM (class only)",
    "B2": "+ AST slicing",
    "B3": "+ SDK anchors (full)",
}


def _pairs(results: list[ClassResult], mapping: R8Mapping) -> list[tuple[str, str]]:
    entries = [(res.target_class, r.identifier.kind.value, r.identifier.name, r.new_name)
               for res in results for r in res.renames]
    return ground_truth_pairs(entries, mapping)[0]   # human-written names only


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dex", required=True, help="input .dex / .apk / .jar")
    ap.add_argument("--mapping", required=True, help="R8 mapping.txt (ground truth)")
    ap.add_argument("--out", default="out/ablation")
    ap.add_argument("--model", default="qwen2.5-coder:32b")
    ap.add_argument("--backend", default="ollama")
    ap.add_argument("--think", dest="think", action="store_true", default=None)
    ap.add_argument("--no-think", dest="think", action="store_false")
    ap.add_argument("--max-classes", type=int, default=None,
                    help="name only the top-N classes (by obfuscated-identifier count); "
                         "the SAME classes are used for every setup so B1-B3 stay comparable")
    ap.add_argument("--no-recompile", action="store_true", help="skip the javac check (slow on big apps)")
    ap.add_argument("--classpath", default=None,
                    help="javac classpath for recompilability, e.g. 'android.jar;@libs.txt'")
    ap.add_argument("--verify-compile", action="store_true",
                    help="also report recompilability after the compiler safety net, and renames it drops")
    ap.add_argument("--setups", default="B0,B1,B2,B3",
                    help="comma-separated subset to run, e.g. B3 for a model-selection pilot")
    ap.add_argument("--repeats", type=int, default=1,
                    help="run each LLM setup N times; report mean, std, min, max")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--num-ctx", type=int, default=32768, dest="num_ctx",
                    help="model context window in tokens (llama3: 8192; llama3.1 / qwen2.5-coder: up to 32k+)")
    ap.add_argument("--jadx", default="jadx")
    ap.add_argument("--javac", default="javac")
    args = ap.parse_args()

    out = Path(args.out)
    lock = out / ".running.lock"
    if lock.exists():
        # Another run (e.g. a second GPU job given the same app) owns this
        # directory. Wiping it would destroy that run's in-progress results.
        print(f"[ablation] {out} is in use by another run ({lock.read_text(encoding='utf-8').strip()}); skipping")
        return 0
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    import os, socket, time as _time
    lock.write_text(f"pid {os.getpid()} on {socket.gethostname()} since {_time.strftime('%H:%M')}", encoding="utf-8")

    # Phase 1 once.
    print("[ablation] JADX decompiling once ...")
    skeleton = JadxRunner(args.jadx).decompile(Path(args.dex), out / "skeleton")

    mapping = parse_mapping(Path(args.mapping))
    llm = LLMOptions(backend=args.backend, model=args.model, think=args.think,
                     temperature=args.temperature, num_ctx=args.num_ctx)
    client = build_client(llm)
    # Warm-up: load the model onto the GPU before timing-sensitive requests. On a
    # fresh server the first real request otherwise timed out and silently lost
    # the largest class from the first run (seen on Markor and Catima).
    try:
        client.complete("Reply with {\"renames\": []}", "warm-up")
    except Exception as exc:  # noqa: BLE001
        print(f"[ablation] warm-up request failed: {exc}", flush=True)

    # Fix the evaluated class set once, independent of context settings.
    ranker = AstSlicer(ContextOptions()).index_dir(skeleton)
    targets = sorted(((f, ranker.identifier_count(f)) for f in ranker.classes), key=lambda t: t[1], reverse=True)
    targets = [f for f, c in targets if c > 0]
    if args.max_classes:
        targets = targets[: args.max_classes]
    print(f"[ablation] evaluating {len(targets)} classes per setup")

    chosen = [s.strip() for s in args.setups.split(",") if s.strip() in CONFIGS]
    slicers = {name: AstSlicer(CONFIGS[name]).index_dir(skeleton) for name in chosen if CONFIGS[name] is not None}

    runs: list[dict] = []   # one entry per (setup, repeat)
    for rep in range(1, args.repeats + 1):
        for name in chosen:
            ctx = CONFIGS[name]
            if ctx is None and rep > 1:
                continue            # B0 involves no model; once is enough
            tag = f"{name}_r{rep}" if args.repeats > 1 else name
            skin = out / f"skin_{tag}"
            results: list[ClassResult] = []

            if ctx is not None:
                slicer = slicers[name]
                for i, fqn in enumerate(targets, 1):
                    if fqn not in slicer.classes:
                        continue
                    sl = slicer.slice(fqn)
                    if sl.identifiers:
                        results.append(recover_class(client, sl))
                    if i % 10 == 0 or i == len(targets):
                        print(f"[ablation] {tag}: {i}/{len(targets)}", flush=True)

            renames = [r for res in results for r in res.renames]
            Renamer().apply(skeleton, skin, renames)

            pairs = _pairs(results, mapping) if ctx is not None else []
            sim = semantic_similarity(client, pairs) if pairs else 0.0
            exact = (sum(p == t for p, t in pairs) / len(pairs)) if pairs else 0.0
            (out / f"renames_{tag}.json").write_text(json.dumps(
                [{"class": res.target_class, "kind": r.identifier.kind.value, "old": r.identifier.name,
                  "new": r.new_name, "confidence": r.confidence} for res in results for r in res.renames],
                indent=1), encoding="utf-8")
            if args.no_recompile:
                rate, after_ok, before_ok = 0.0, 0, 0
            else:
                rate, after_ok, before_ok = recompilability_rate(
                    skeleton, skin, classpath=args.classpath, javac_bin=args.javac)

            run = {
                "setup": name, "repeat": rep, "description": DESC[name],
                "renames_proposed": len(renames), "identifiers_scored": len(pairs),
                "semantic_similarity": round(sim, 4), "exact_match_rate": round(exact, 4),
                "recompilability_rate": round(rate, 4), "files_compiling": f"{after_ok}/{before_ok}",
            }
            if args.verify_compile and ctx is not None:
                vskin = out / f"skin_{tag}_verified"
                _, dropped = Renamer().apply_verified(skeleton, vskin, renames, args.classpath, args.javac)
                vrate, vafter, vbefore = recompilability_rate(
                    skeleton, vskin, classpath=args.classpath, javac_bin=args.javac)
                run.update({"verified_recompilability": round(vrate, 4),
                            "verified_files_compiling": f"{vafter}/{vbefore}",
                            "renames_dropped_by_verify": len(dropped)})
            runs.append(run)
            print(f"[ablation] {tag}: {run}", flush=True)

    rows = _aggregate(runs)
    (out / "ablation_runs.json").write_text(json.dumps(runs, indent=2), encoding="utf-8")
    _write_reports(out, rows, args)
    lock.unlink(missing_ok=True)
    print(f"\nWrote {out/'ablation.md'}, {out/'ablation.csv'}, {out/'ablation.json'}")
    return 0


def _aggregate(runs: list[dict]) -> list[dict]:
    """Mean / std / min / max of each metric per setup across repeats."""
    import statistics as st

    rows = []
    for name in CONFIGS:
        rs = [r for r in runs if r["setup"] == name]
        if not rs:
            continue
        row = {"setup": name, "description": DESC[name], "repeats": len(rs)}
        for key in ("semantic_similarity", "exact_match_rate", "identifiers_scored", "renames_proposed"):
            vals = [r[key] for r in rs]
            row[f"{key}_mean"] = round(st.mean(vals), 4)
            row[f"{key}_std"] = round(st.pstdev(vals), 4) if len(vals) > 1 else 0.0
            row[f"{key}_min"], row[f"{key}_max"] = min(vals), max(vals)
        row["recompilability_rate"] = rs[-1]["recompilability_rate"]
        row["files_compiling"] = rs[-1]["files_compiling"]
        rows.append(row)
    return rows


def _write_reports(out: Path, rows: list[dict], args) -> None:
    (out / "ablation.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")

    with (out / "ablation.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    think = " --no-think" if args.think is False else ""
    lines = [
        f"# B0-B3 ablation ({args.model}{think}, num_ctx={args.num_ctx}, "
        f"temperature={args.temperature}, repeats={args.repeats})",
        "",
        "| Setup | Context | Scored (n) | Semantic sim (mean ± std) | Exact match (mean ± std) | Recompilability |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['setup']} | {r['description']} | {r['identifiers_scored_mean']:.0f} | "
            f"{r['semantic_similarity_mean']:.3f} ± {r['semantic_similarity_std']:.3f} | "
            f"{r['exact_match_rate_mean']:.1%} ± {r['exact_match_rate_std']:.1%} | "
            f"{r['recompilability_rate']} ({r['files_compiling']}) |"
        )
    (out / "ablation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
