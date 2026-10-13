"""Summarize the final evaluation into report tables (Markdown + CSV).

Reads, per app, <final_eval>/<app>__<model-tag>/scores.json (tools/score_from_renames.py;
falls back to the in-run ablation_runs.json), recompile.json
(tools/recompile_from_renames.py) and the saved renames_*.json, and produces:
  1. per-app B1-B3 similarity and exact match (mean +/- std over valid repeats);
  2. recompilability per app: raw and with the compiler safety net;
  3. exact match ignoring naming convention (`_field`, UPPER_SNAKE, case);
  4. each ablation step's exact-match change with a paired bootstrap 95% CI;
  5. the same grouped by language (Java / mixed / Kotlin);
  6. exact match split by whether the true name leaks via a string literal;
  7. a per-class language split of exact match inside each app, using the source
     file R8 records for every class (".java" vs ".kt") - for the mixed app this
     compares the two languages with the app held constant.

Example:
    python tools/summarize_final.py --final %TEMP%/final_eval --data %TEMP% --out docs/final_tables.md
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.datasets.mapping import parse_mapping
from dex_deob.validation.metrics import ground_truth_pairs, is_compiler_generated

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


def convention_free(name: str) -> str:
    """A name with naming-convention noise removed: leading underscores (`_context`,
    Aegis/Markor's field style), inner underscores (`AUTOSAVE_NOTES`) and case."""
    return name.lstrip("_").replace("_", "").lower()


def exact_convention_free(run_dir: Path, mapping, setup: str, repeats: list[int]) -> tuple[float, float]:
    """(exact, convention-free exact) for one setup, mean over the given repeats."""
    ex, nx = [], []
    for k in repeats:
        f = run_dir / f"renames_{setup}_r{k}.json"
        entries = [(r["class"], r["kind"], r["old"], r["new"]) for r in json.loads(f.read_text(encoding="utf-8"))]
        pairs, _, _ = ground_truth_pairs(entries, mapping)
        if pairs:
            ex.append(sum(p == t for p, t in pairs) / len(pairs))
            nx.append(sum(convention_free(p) == convention_free(t) for p, t in pairs) / len(pairs))
    return (st.mean(ex), st.mean(nx)) if ex else (0.0, 0.0)


def keyed_hits(run_dir: Path, mapping, tag: str) -> dict[tuple, int]:
    """(class, kind, obfuscated name) -> 1 if the predicted name equals the truth."""
    out = {}
    f = run_dir / f"renames_{tag}.json"
    for r in json.loads(f.read_text(encoding="utf-8")):
        truth = (mapping.original_class(r["class"]) if r["kind"] == "class"
                 else mapping.original_member(r["class"], r["old"], r["kind"]))
        if not truth:
            continue
        truth = truth.rsplit(".", 1)[-1]
        if not is_compiler_generated(truth):
            out[(r["class"], r["kind"], r["old"])] = int(r["new"] == truth)
    return out


def paired_delta_ci(a: dict, b: dict, n_boot: int = 2000, seed: int = 0) -> tuple[float, float, float, int]:
    """Exact-match difference b - a over identifiers both runs named, with a 95%
    bootstrap CI (identifiers resampled with replacement). Repeats are identical
    at temperature 0, so this is the uncertainty that matters: which identifiers
    happened to be in the sample, not model noise."""
    keys = sorted(set(a) & set(b))
    if not keys:
        return 0.0, 0.0, 0.0, 0
    d = [b[k] - a[k] for k in keys]
    rng = random.Random(seed)
    boots = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(n_boot))
    return sum(d) / len(d), boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot)], len(keys)


STRING_LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def exact_by_leakage(run_dir: Path, mapping, tag: str) -> dict[str, list[int]]:
    """Split exact match by whether the identifier's true name is visible inside a
    string literal of the decompiled file the model saw (data-class toString(),
    log tags, preference keys...). Returns {"leaked": [hits, n], "clean": [hits, n]}."""
    src = run_dir / "skeleton" / "sources"
    if not src.exists():
        src = run_dir / "skeleton"
    literals: dict[str, str] = {}
    out = {"leaked": [0, 0], "clean": [0, 0]}
    for r in json.loads((run_dir / f"renames_{tag}.json").read_text(encoding="utf-8")):
        truth = (mapping.original_class(r["class"]) if r["kind"] == "class"
                 else mapping.original_member(r["class"], r["old"], r["kind"]))
        if not truth:
            continue
        truth = truth.rsplit(".", 1)[-1]
        if is_compiler_generated(truth):
            continue
        top = r["class"].split("$")[0]
        if top not in literals:
            f = src / (top.replace(".", "/") + ".java")
            text = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
            literals[top] = " ".join(STRING_LITERAL.findall(text))
        short = truth.split("$")[-1]
        leaked = len(short) > 2 and re.search(
            r"(?<![A-Za-z0-9_])" + re.escape(short) + r"(?![A-Za-z0-9_])", literals[top]) is not None
        b = out["leaked" if leaked else "clean"]
        b[0] += r["new"] == truth
        b[1] += 1
    return out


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
    rows, lines, recompile_rows, convention_rows, delta_rows, leak_rows = [], ["# Final evaluation tables", ""], [], [], [], []
    lines += ["## Per app (mean ± std over repeats)", "",
              "| App | Lang | Setup | Scored (n) | Semantic sim | Exact match |",
              "|---|---|---|---|---|---|"]
    for app in LANG:
        d = final / f"{app}__{args.model_tag}"
        # Per-run sim/exact: prefer offline scores.json (robust to crashed runs),
        # else the in-run ablation_runs.json.
        if (d / "scores.json").exists():
            runs = json.loads((d / "scores.json").read_text(encoding="utf-8"))
        elif (d / "ablation_runs.json").exists():
            runs = json.loads((d / "ablation_runs.json").read_text(encoding="utf-8"))
        else:
            lines.append(f"| {NAMES[app]} | {LANG[app]} | — | *not scored yet* | | |")
            continue
        offline = {e["run"]: e for e in
                   (json.loads((d / "recompile.json").read_text(encoding="utf-8")) if (d / "recompile.json").exists() else [])}
        for s in SETUPS:
            rr_all = [x for x in runs if x["setup"] == s]
            if not rr_all:
                continue
            rr, excluded = valid_repeats(d, runs, s)
            if not rr:
                rr = rr_all
            # recompilability per kept repeat (offline), else whatever a run recorded
            kept_tags = [f"{s}_r{x['repeat']}" for x in rr]
            hits = [offline[t] for t in kept_tags if t in offline]
            raw = st.mean(h["recompilability_raw"] for h in hits) if hits else None
            ver = [h["recompilability_verified"] for h in hits]
            dropped = [h["renames_dropped_by_verify"] for h in hits]
            compiling = f"{hits[0]['files_compiling_after_raw']}/{hits[0]['files_compiling_before']}" if hits else "—"
            row = {
                "app": app, "lang": LANG[app], "setup": s,
                "scored": st.mean(x["identifiers_scored"] for x in rr),
                "sim_mean": st.mean(x["semantic_similarity"] for x in rr),
                "sim_std": st.pstdev(x["semantic_similarity"] for x in rr) if len(rr) > 1 else 0.0,
                "exact_mean": st.mean(x["exact_match_rate"] for x in rr),
                "exact_std": st.pstdev(x["exact_match_rate"] for x in rr) if len(rr) > 1 else 0.0,
                "recompile_raw": raw, "files_compiling": compiling,
                "recompile_verified": st.mean(ver) if ver else None,
                "dropped_mean": st.mean(dropped) if dropped else None,
                "repeats_used": len(rr), "repeats_excluded": excluded,
            }
            rows.append(row)
            if s != "B0":
                lines.append(
                    f"| {NAMES[app]} | {LANG[app]} | {s} | {row['scored']:.0f} | {ms(row['sim_mean'], row['sim_std'])} | "
                    f"{ms(row['exact_mean'], row['exact_std'], True)} |"
                    + (f" *({excluded} repeat excluded: class failed to return)*" if excluded else ""))
        recompile_rows.append((app, [e for k, e in offline.items() if not k.startswith("B0")]))
        mp = data / f"{app}_ds" / "mapping.txt"
        if mp.exists():
            mapping = parse_mapping(mp)
            conv = []
            for s in SETUPS[1:]:
                rr, _ = valid_repeats(d, runs, s)
                conv.append(exact_convention_free(d, mapping, s, [x["repeat"] for x in rr]))
            convention_rows.append((app, conv))
            rep = {}
            for st_ in SETUPS[1:]:
                rr, _ = valid_repeats(d, runs, st_)
                if rr:
                    rep[st_] = f"{st_}_r{rr[0]['repeat']}"
            deltas = []
            for x, y in (("B1", "B2"), ("B2", "B3"), ("B1", "B3")):
                if x in rep and y in rep:
                    deltas.append((f"{y} − {x}", paired_delta_ci(keyed_hits(d, mapping, rep[x]),
                                                                 keyed_hits(d, mapping, rep[y]))))
            delta_rows.append((app, deltas))
            if "B2" in rep:
                leak_rows.append((app, exact_by_leakage(d, mapping, rep["B2"])))

    lines += ["", "## Recompilability (per app; identical across setups/repeats, so one run each)", "",
              "| App | Lang | Decompiled files compiling | After renaming (raw) | After safety net | Renames rolled back | Run |",
              "|---|---|---|---|---|---|---|"]
    for app, es in recompile_rows:
        if not es:
            continue
        e = es[-1]
        b = e["files_compiling_before"]
        lines.append(f"| {NAMES[app]} | {LANG[app]} | {b} | {e['files_compiling_after_raw']}/{b} ({e['recompilability_raw']:.1%}) | "
                     f"{e['files_compiling_after_verified']}/{b} ({e['recompilability_verified']:.1%}) | "
                     f"{e['renames_dropped_by_verify']}/{e['renames']} | {e['run']} |")

    lines += ["", "## Exact match ignoring naming convention (leading/inner underscores, case)", "",
              "| App | Lang | B1 | B2 | B3 |", "|---|---|---|---|---|"]
    for app, conv in convention_rows:
        lines.append(f"| {NAMES[app]} | {LANG[app]} | " +
                     " | ".join(f"{e:.1%} → {n:.1%}" for e, n in conv) + " |")

    lines += ["", "## Ablation steps: exact-match change with 95% CI (paired over identifiers, bootstrap)", "",
              "| App | Lang | B2 − B1 (AST slicing) | B3 − B2 (SDK anchors) | B3 − B1 |", "|---|---|---|---|---|"]
    for app, deltas in delta_rows:
        cells = [f"{m:+.1%} [{lo:+.1%}, {hi:+.1%}]" + (" *" if lo > 0 or hi < 0 else "")
                 for _, (m, lo, hi, n) in deltas]
        lines.append(f"| {NAMES[app]} | {LANG[app]} | " + " | ".join(cells) + " |")
    lines += ["", r"\* the 95% interval excludes zero."]

    lines += ["", "## Exact match vs string-literal leakage (B2)", "",
              "True names visible in a string literal of the decompiled class (e.g. Kotlin data-class "
              "`toString()`); R8 never rewrites strings, so real release APKs carry them too.", "",
              "| App | Lang | Identifiers visible in a literal | Exact on those | Exact on the rest |",
              "|---|---|---|---|---|"]
    for app, lk in leak_rows:
        (lh, ln), (ch, cn) = lk["leaked"], lk["clean"]
        lines.append(f"| {NAMES[app]} | {LANG[app]} | {ln}/{ln + cn} ({ln / (ln + cn):.1%}) | "
                     f"{lh / ln if ln else 0:.1%} | {ch / cn if cn else 0:.1%} |")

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
