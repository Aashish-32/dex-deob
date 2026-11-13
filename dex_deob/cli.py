"""Command-line interface.

    python -m dex_deob run   app.apk --out ./out            # qwen3.6:27b by default
    python -m dex_deob slice ./out/skeleton --class a
    python -m dex_deob eval  ./out --mapping mapping.txt
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config, ContextOptions, LLMOptions


def _build_config(args: argparse.Namespace) -> Config:
    ctx = ContextOptions(
        slice_ast=not args.no_slice,
        inject_sdk_anchors=not args.no_anchors,
        parser=args.parser,
    )
    llm = LLMOptions(backend=args.backend, model=args.model, think=args.think, num_ctx=args.num_ctx)
    if getattr(args, "api_base", None):
        llm.api_base = args.api_base
    return Config(
        input_path=getattr(args, "input", None),
        out_dir=Path(args.out),
        context=ctx,
        llm=llm,
        confidence_threshold=args.min_confidence,
        max_classes=args.max_classes,
        classpath=getattr(args, "classpath", None),
        verify_compile=getattr(args, "verify_compile", False),
        verbose=args.verbose,
        fresh=getattr(args, "fresh", False),
    )


# --------------------------------------------------------------------------
def cmd_run(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline

    from .phase1_skeleton.jadx_runner import JadxError
    from .phase2_skin.llm_client import ModelUnavailable

    cfg = _build_config(args)
    try:
        renames = Pipeline(cfg).run()
    except (ModelUnavailable, JadxError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Done. {len(renames)} renames. Output in {cfg.skin_dir}")
    print(f"Rename map: {cfg.work_dir / 'renames.json'}")
    return 0


def cmd_slice(args: argparse.Namespace) -> int:
    from .context.ast_slicer import AstSlicer

    cfg = _build_config(args)
    slicer = AstSlicer(cfg.context).index_dir(Path(args.skeleton))
    if args.target:
        slice_ = slicer.slice(args.target)
        from .phase2_skin.prompt import build_prompt

        print(build_prompt(slice_))
    else:
        print(f"Indexed {len(slicer.classes)} classes:")
        for fqn in sorted(slicer.classes):
            ids = slicer.slice(fqn).identifiers
            if ids:
                print(f"  {fqn}  ({len(ids)} obfuscated identifiers)")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from .datasets.mapping import parse_mapping
    from .phase2_skin.llm_client import build_client
    from .validation.metrics import ground_truth_pairs, recompilability_rate, semantic_similarity

    cfg = _build_config(args)
    out = Path(args.out)
    report: dict = {}

    # Skin quality (needs ground truth).
    if args.mapping:
        mapping = parse_mapping(Path(args.mapping))
        renames_file = cfg.work_dir / "renames.json"
        if not renames_file.exists():
            print(f"No rename map at {renames_file}; run `run` first.", file=sys.stderr)
            return 2
        proposed = json.loads(renames_file.read_text(encoding="utf-8"))
        entries = [(fqn, it.get("kind"), it["old"], it["new"]) for fqn, items in proposed.items() for it in items]
        pairs, missing, synthetic = ground_truth_pairs(entries, mapping)
        client = build_client(cfg.llm)
        report["semantic_similarity"] = semantic_similarity(client, pairs)
        report["n_identifiers_scored"] = len(pairs)
        report["n_renames_proposed"] = len(entries)
        report["n_without_ground_truth"] = missing
        report["n_compiler_generated_excluded"] = synthetic
        report["exact_match_rate"] = (sum(p == t for p, t in pairs) / len(pairs)) if pairs else 0.0

    # Skeleton integrity.
    if not args.no_recompile and (out / "skeleton").exists() and (out / "skin").exists():
        rate, still, base = recompilability_rate(
            out / "skeleton", out / "skin", classpath=args.classpath, javac_bin=cfg.javac_bin
        )
        report["recompilability_rate"] = rate
        report["files_compiling_after"] = still
        report["files_compiling_before"] = base

    print(json.dumps(report, indent=2))
    (out / "eval.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    # Shared options live on a parent parser so they work both before AND after
    # the subcommand, e.g. `dex_deob run app.apk --out ./out --model llama3:8b`.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", default="out", help="output directory (default: out)")
    common.add_argument("--backend", default="ollama", choices=["ollama", "openai", "echo"])
    common.add_argument("--model", default="qwen3.6:27b",
                        help="LLM model id (default: the best model in the evaluation; small local alternative: llama3:8b)")
    common.add_argument("--num-ctx", type=int, default=32768, dest="num_ctx",
                        help="model context window in tokens (default 32768; llama3:8b supports 8192, llama3.1:8b 24576)")
    common.add_argument("--api-base", dest="api_base", default=None,
                        help="OpenAI-compatible base URL (e.g. vLLM on Unity: http://localhost:8000/v1)")
    common.add_argument("--min-confidence", type=float, default=0.5, dest="min_confidence")
    common.add_argument("--max-classes", type=int, default=None, dest="max_classes",
                        help="cap classes sent to the LLM (bounds large real-app runs)")
    common.add_argument("--no-slice", action="store_true", help="ablation: disable AST slicing (B1)")
    common.add_argument("--no-anchors", action="store_true", help="ablation: disable SDK anchors (B2)")
    common.add_argument("--parser", choices=["treesitter", "javalang"], default="treesitter",
                        help="Java parser for identifier extraction (treesitter tolerates invalid JADX output)")
    common.add_argument("--think", dest="think", action="store_true", default=None,
                        help="enable reasoning for thinking models (default: off for qwen3.x, else server default)")
    common.add_argument("--no-think", dest="think", action="store_false",
                        help="disable reasoning (e.g. qwen3) — avoids recall collapse with JSON output")
    common.add_argument("-v", "--verbose", action="store_true")

    p = argparse.ArgumentParser(prog="dex_deob", description=__doc__, parents=[common])
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", parents=[common], help="full pipeline: APK/JAR -> de-obfuscated Java")
    r.add_argument("input", help="path to .apk / .jar / .dex")
    r.add_argument("--classpath", default=None,
                   help="javac classpath for the app's libraries, e.g. 'android.jar;@libs.txt'")
    r.add_argument("--verify-compile", action="store_true", dest="verify_compile",
                   help="compiler safety net: roll back renames that break a file (needs --classpath)")
    r.add_argument("--fresh", action="store_true",
                   help="start over; by default a rerun with the same input and settings resumes "
                        "from <out>/work/progress.jsonl")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("slice", parents=[common], help="index decompiled Java and show slices/prompts")
    s.add_argument("skeleton", help="directory of decompiled .java")
    s.add_argument("--class", dest="target", help="target class to build a prompt for")
    s.set_defaults(func=cmd_slice)

    e = sub.add_parser("eval", parents=[common], help="evaluate an output dir against R8 ground truth")
    e.add_argument("--mapping", help="path to R8 mapping.txt")
    e.add_argument("--classpath", default=None,
                   help="javac classpath for recompilability (e.g. path to android.jar for real APKs)")
    e.add_argument("--no-recompile", action="store_true",
                   help="skip the javac recompilability check (slow on large apps)")
    e.set_defaults(func=cmd_eval)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
