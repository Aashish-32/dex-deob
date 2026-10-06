"""Corpus driver: build several R8 apps, run the B0-B3 ablation on each, aggregate.

For every app it calls tools/build_dataset.py (javac -> jar -> R8 -> dex+mapping)
then tools/run_ablation.py, and finally averages each metric per setup across apps
so the evaluation is not resting on a single sample.

Example:
    python tools/run_corpus.py --out out/corpus --model llama3:8b
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (app name, source dir). Add rows here to grow the corpus.
APPS = [
    ("auth", "samples/app_src"),
    ("store", "samples/app2_src"),
]


def _run(cmd: list[str]) -> None:
    print("$", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="out/corpus")
    ap.add_argument("--model", default="llama3:8b")
    ap.add_argument("--no-think", dest="think", action="store_false", default=None)
    ap.add_argument("--rules", default="samples/r8-rules.pro")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    py = sys.executable

    per_app: dict[str, list[dict]] = {}
    for name, src in APPS:
        ds = out / name / "ds"
        abl = out / name / "abl"
        _run([py, str(ROOT / "tools/build_dataset.py"), "--src", src, "--rules", args.rules, "--out", str(ds)])
        cmd = [py, str(ROOT / "tools/run_ablation.py"),
               "--dex", str(ds / "classes.dex"), "--mapping", str(ds / "mapping.txt"),
               "--out", str(abl), "--model", args.model]
        if args.think is False:
            cmd.append("--no-think")
        _run(cmd)
        per_app[name] = json.loads((abl / "ablation.json").read_text(encoding="utf-8"))

    # Aggregate per setup across apps.
    setups = [r["setup"] for r in next(iter(per_app.values()))]
    agg = []
    for s in setups:
        rows = [r for app in per_app.values() for r in app if r["setup"] == s]
        n = len(rows)
        agg.append({
            "setup": s,
            "description": rows[0]["description"],
            "apps": n,
            "mean_semantic_similarity": round(sum(r["semantic_similarity"] for r in rows) / n, 4),
            "mean_recompilability": round(sum(r["recompilability_rate"] for r in rows) / n, 4),
            "total_scored": sum(r["identifiers_scored"] for r in rows),
            "total_renames": sum(r["renames_proposed"] for r in rows),
        })

    _write(out, args, per_app, agg)
    print("\n=== Corpus aggregate (mean across apps) ===")
    for r in agg:
        print(r)
    print(f"\nWrote {out/'corpus.md'}, {out/'corpus.json'}")
    return 0


def _write(out: Path, args, per_app: dict, agg: list[dict]) -> None:
    (out / "corpus.json").write_text(
        json.dumps({"per_app": per_app, "aggregate": agg}, indent=2), encoding="utf-8"
    )
    lines = [
        f"# Corpus ablation ({args.model}{' --no-think' if args.think is False else ''})",
        "",
        f"Apps: {', '.join(name for name, _ in APPS)}",
        "",
        "## Aggregate (mean across apps)",
        "",
        "| Setup | Context | Apps | Mean sim | Mean recompil | Total scored |",
        "|---|---|---|---|---|---|",
    ]
    for r in agg:
        lines.append(
            f"| {r['setup']} | {r['description']} | {r['apps']} | "
            f"{r['mean_semantic_similarity']} | {r['mean_recompilability']} | {r['total_scored']} |"
        )
    (out / "corpus.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
