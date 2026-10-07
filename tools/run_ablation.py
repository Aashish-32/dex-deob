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
    ap.add_argument("--model", default="llama3:8b")
    ap.add_argument("--backend", default="ollama")
    ap.add_argument("--think", dest="think", action="store_true", default=None)
    ap.add_argument("--no-think", dest="think", action="store_false")
    ap.add_argument("--max-classes", type=int, default=None,
                    help="name only the top-N classes (by obfuscated-identifier count); "
                         "the SAME classes are used for every setup so B1-B3 stay comparable")
    ap.add_argument("--no-recompile", action="store_true", help="skip the javac check (slow on big apps)")
    ap.add_argument("--jadx", default="jadx")
    ap.add_argument("--javac", default="javac")
    args = ap.parse_args()

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # Phase 1 once.
    print("[ablation] JADX decompiling once ...")
    skeleton = JadxRunner(args.jadx).decompile(Path(args.dex), out / "skeleton")

    mapping = parse_mapping(Path(args.mapping))
    llm = LLMOptions(backend=args.backend, model=args.model, think=args.think)
    client = build_client(llm)

    # Fix the evaluated class set once, independent of context settings.
    ranker = AstSlicer(ContextOptions()).index_dir(skeleton)
    targets = sorted(((f, ranker.identifier_count(f)) for f in ranker.classes), key=lambda t: t[1], reverse=True)
    targets = [f for f, c in targets if c > 0]
    if args.max_classes:
        targets = targets[: args.max_classes]
    print(f"[ablation] evaluating {len(targets)} classes per setup")

    rows = []
    for name, ctx in CONFIGS.items():
        skin = out / f"skin_{name}"
        results: list[ClassResult] = []

        if ctx is not None:
            slicer = AstSlicer(ctx).index_dir(skeleton)
            for i, fqn in enumerate(targets, 1):
                if fqn not in slicer.classes:
                    continue
                sl = slicer.slice(fqn)
                if sl.identifiers:
                    results.append(recover_class(client, sl))
                if i % 10 == 0 or i == len(targets):
                    print(f"[ablation] {name}: {i}/{len(targets)}", flush=True)

        renames = [r for res in results for r in res.renames]
        Renamer().apply(skeleton, skin, renames)

        pairs = _pairs(results, mapping) if ctx is not None else []
        sim = semantic_similarity(client, pairs) if pairs else 0.0
        n_scored = len(pairs)
        exact = (sum(p == t for p, t in pairs) / len(pairs)) if pairs else 0.0
        (out / f"renames_{name}.json").write_text(json.dumps(
            [{"class": res.target_class, "kind": r.identifier.kind.value, "old": r.identifier.name,
              "new": r.new_name, "confidence": r.confidence} for res in results for r in res.renames],
            indent=1), encoding="utf-8")
        if args.no_recompile:
            rate, after_ok, before_ok = 0.0, 0, 0
        else:
            rate, after_ok, before_ok = recompilability_rate(skeleton, skin, javac_bin=args.javac)

        row = {
            "setup": name,
            "description": DESC[name],
            "renames_proposed": len(renames),
            "identifiers_scored": n_scored,
            "semantic_similarity": round(sim, 4),
            "exact_match_rate": round(exact, 4),
            "recompilability_rate": round(rate, 4),
            "files_compiling": f"{after_ok}/{before_ok}",
        }
        rows.append(row)
        print(f"[ablation] {name}: {row}")

    _write_reports(out, rows, args)
    print(f"\nWrote {out/'ablation.md'}, {out/'ablation.csv'}, {out/'ablation.json'}")
    return 0


def _write_reports(out: Path, rows: list[dict], args) -> None:
    (out / "ablation.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")

    with (out / "ablation.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    lines = [
        f"# B0-B3 ablation ({args.model}{' --no-think' if args.think is False else ''})",
        "",
        "| Setup | Context | Renames | Scored (n) | Semantic sim | Recompilability |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['setup']} | {r['description']} | {r['renames_proposed']} | "
            f"{r['identifiers_scored']} | {r['semantic_similarity']} | "
            f"{r['recompilability_rate']} ({r['files_compiling']}) |"
        )
    (out / "ablation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
