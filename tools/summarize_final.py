"""Summarize the final evaluation into report tables (Markdown + CSV).

Reads <final_eval>/<app>__<model-tag>/ablation.json (+ per-run renames) written by
scripts/run_final_eval.ps1 and produces:
  1. per-app B0-B3 table: similarity and exact match (mean +/- std over repeats),
     recompilability raw and with the compiler safety net, renames rolled back;
  2. the same grouped by language (Java / mixed / Kotlin);
  3. a per-class language split of exact match inside each app, using the source
     file R8 records for every class (".java" vs ".kt") - for the mixed app this
     compares the two languages with the app held constant.

Example:
    python tools/summarize_final.py --final %TEMP%/final_eval --data %TEMP% --out docs/final_tables.md
"""

from __future__ import annotations

import argparse
import json
import re
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.datasets.mapping import parse_mapping
from dex_deob.validation.metrics import is_compiler_generated

LANG = {"markor": "Java", "aegis": "Java", "catima": "Mixed", "fnotes": "Kotlin", "todo": "Kotlin"}
NAMES = {"markor": "Markor", "aegis": "Aegis", "catima": "Catima", "fnotes": "Fossify Notes", "todo": "TODO (Compose)"}
SETUPS = ["B0", "B1", "B2", "B3"]


def source_language(mapping_path: Path) -> dict[str, str]:
    """obfuscated class fqn -> 'java' | 'kt', from R8's sourceFile records."""
    out: dict[str, str] = {}
    current = None
    for line in mapping_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^(\S+) -> (\S+):$", line)
        if m:
            current = m.group(2)
            continue
        if current and '"sourceFile"' in line:
            f = re.search(r'"fileName":"([^"]+)"', line)
            if f:
                out[current] = "kt" if f.group(1).endswith(".kt") else "java"
            current = None
    return out


def exact_by_language(run_dir: Path, mapping_path: Path) -> dict[str, list[float]]:
    """For every saved B3 run: exact-match rate per source language."""
    mapping = parse_mapping(mapping_path)
    lang = source_language(mapping_path)
    per_lang: dict[str, list[float]] = {}
    for f in sorted(run_dir.glob("renames_B3*.json")):
        hits: dict[str, list[int]] = {}
        for r in json.loads(f.read_text(encoding="utf-8")):
            truth = (mapping.original_class(r["class"]) if r["kind"] == "class"
                     else mapping.original_member(r["class"], r["old"], r["kind"]))
            if not truth:
                continue
            truth = truth.rsplit(".", 1)[-1]
            if is_compiler_generated(truth):
                continue
            l = lang.get(r["class"], "?")
            h = hits.setdefault(l, [0, 0])
            h[0] += r["new"] == truth
            h[1] += 1
        for l, (hit, n) in hits.items():
            if n:
                per_lang.setdefault(l, []).append(hit / n)
    return per_lang


def valid_repeats(run_dir: Path, runs: list[dict], setup: str) -> tuple[list[dict], int]:
    """Drop repeats where a class failed to return (e.g. a request timed out while
    the model was still loading): a repeat is excluded if some class has renames
    in every OTHER repeat of this setup but none in it. Returns (kept, n_excluded)."""
    rs = [r for r in runs if r["setup"] == setup]
    if len(rs) < 2:
        return rs, 0
    classes = {}
    for r in rs:
        f = run_dir / f"renames_{setup}_r{r['repeat']}.json"
        classes[r["repeat"]] = ({x["class"] for x in json.loads(f.read_text(encoding="utf-8"))}
                                if f.exists() else None)
    kept = []
    for r in rs:
        mine = classes[r["repeat"]]
        others = [c for k, c in classes.items() if k != r["repeat"] and c is not None]
        if mine is not None and others and (set.intersection(*others) - mine):
            continue
        kept.append(r)
    return kept, len(rs) - len(kept)


def ms(mean: float, std: float, pct: bool = False) -> str:
    return f"{mean:.1%} ± {std:.1%}" if pct else f"{mean:.3f} ± {std:.3f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--final", required=True, help="final_eval output dir")
    ap.add_argument("--data", required=True, help="dir holding <app>_ds datasets")
    ap.add_argument("--model-tag", default="qwen2_5-coder_32b")
    ap.add_argument("--out", default="docs/final_tables.md")
    args = ap.parse_args()

    final, data = Path(args.final), Path(args.data)
    rows, lines = [], ["# Final evaluation tables", ""]
    lines += ["## Per app (mean ± std over repeats)", "",
              "| App | Lang | Setup | Scored (n) | Semantic sim | Exact match | Recompile (raw) | Recompile (safety net) | Renames rolled back |",
              "|---|---|---|---|---|---|---|---|---|"]
    for app in LANG:
        d = final / f"{app}__{args.model_tag}"
        if not (d / "ablation.json").exists():
            lines.append(f"| {NAMES[app]} | {LANG[app]} | — | *not finished* | | | | | |")
            continue
        agg = {r["setup"]: r for r in json.loads((d / "ablation.json").read_text(encoding="utf-8"))}
        runs = json.loads((d / "ablation_runs.json").read_text(encoding="utf-8")) if (d / "ablation_runs.json").exists() else []
        offline = json.loads((d / "recompile.json").read_text(encoding="utf-8")) if (d / "recompile.json").exists() else []
        for s in SETUPS:
            r = agg.get(s)
            if not r:
                continue
            rr, excluded = valid_repeats(d, runs, s) if runs else ([], 0)
            if rr and s != "B0":
                sims = [x["semantic_similarity"] for x in rr]
                exs = [x["exact_match_rate"] for x in rr]
                r = dict(r, semantic_similarity_mean=st.mean(sims), exact_match_rate_mean=st.mean(exs),
                         semantic_similarity_std=st.pstdev(sims) if len(sims) > 1 else 0.0,
                         exact_match_rate_std=st.pstdev(exs) if len(exs) > 1 else 0.0,
                         identifiers_scored_mean=st.mean(x["identifiers_scored"] for x in rr))
            vr = [x.get("verified_recompilability") for x in rr if x.get("verified_recompilability") is not None]
            dropped = [x.get("renames_dropped_by_verify", 0) for x in rr]
            raw_rate, compiling = r["recompilability_rate"], r["files_compiling"]
            # Offline compile results (tools/recompile_from_renames.py) take
            # precedence: runs with -NoRecompile have no in-run compile numbers.
            off = {e["run"]: e for e in offline}
            kept_tags = [f"{s}_r{x['repeat']}" for x in rr] or [s]
            hits = [off[t] for t in kept_tags if t in off] or ([off[s]] if s in off else [])
            if hits:
                raw_rate = st.mean(h["recompilability_raw"] for h in hits)
                vr = [h["recompilability_verified"] for h in hits]
                dropped = [h["renames_dropped_by_verify"] for h in hits]
                compiling = f"{hits[0]['files_compiling_after_raw']}/{hits[0]['files_compiling_before']}"
            row = {
                "app": app, "lang": LANG[app], "setup": s,
                "scored": r["identifiers_scored_mean"],
                "sim_mean": r["semantic_similarity_mean"], "sim_std": r["semantic_similarity_std"],
                "exact_mean": r["exact_match_rate_mean"], "exact_std": r["exact_match_rate_std"],
                "recompile_raw": raw_rate, "files_compiling": compiling,
                "recompile_verified": st.mean(vr) if vr else None,
                "dropped_mean": st.mean(dropped) if dropped else 0,
                "repeats_used": len(rr), "repeats_excluded": excluded,
            }
            rows.append(row)
            if s == "B0":
                base = (f"{offline[0]['files_compiling_before']} files compile" if offline
                        else r["files_compiling"])
                lines.append(f"| {NAMES[app]} | {LANG[app]} | B0 | — | — | — | baseline: {base} | — | — |")
            else:
                ver = f"{row['recompile_verified']:.1%}" if row["recompile_verified"] is not None else "—"
                lines.append(
                    f"| {NAMES[app]} | {LANG[app]} | {s} | {row['scored']:.0f} | {ms(row['sim_mean'], row['sim_std'])} | "
                    f"{ms(row['exact_mean'], row['exact_std'], True)} | {row['recompile_raw']:.1%} | {ver} | {row['dropped_mean']:.0f} |"
                    + (f" *({excluded} repeat(s) excluded: class failed to return)*" if excluded else ""))

    lines += ["", "## By language group (mean of per-app means)", "",
              "| Group | Setup | Apps | Semantic sim | Exact match |", "|---|---|---|---|---|"]
    for g in ("Java", "Mixed", "Kotlin"):
        for s in SETUPS[1:]:
            rs = [r for r in rows if r["lang"] == g and r["setup"] == s]
            if rs:
                lines.append(f"| {g} | {s} | {len(rs)} | {st.mean(r['sim_mean'] for r in rs):.3f} | "
                             f"{st.mean(r['exact_mean'] for r in rs):.1%} |")

    lines += ["", "## Exact match by source language of the class (B3, mean over repeats)", "",
              "| App | .java classes | .kt classes |", "|---|---|---|"]
    for app in LANG:
        d = final / f"{app}__{args.model_tag}"
        mp = data / f"{app}_ds" / "mapping.txt"
        if not d.exists() or not mp.exists():
            continue
        pl = exact_by_language(d, mp)
        fmt = lambda xs: f"{st.mean(xs):.1%} (n={len(xs)} runs)" if xs else "—"
        lines.append(f"| {NAMES[app]} | {fmt(pl.get('java', []))} | {fmt(pl.get('kt', []))} |")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    import csv
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"wrote {out} and {out.with_suffix('.csv')} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
