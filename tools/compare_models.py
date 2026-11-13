"""Compare models on the full-app evaluation (every class, B2), name by name.

For each app, reads <full>/<app>__<tag>/per_name_B2_r1.json (from
score_from_renames.py) for every model tag, and optionally recompile_cmp.json
(recompile_from_renames.py --out-name recompile_cmp.json, all models compiled
against the same classpath). Writes Markdown + CSV:

  1. per app and model: names scored, similarity, exact match, recompilability;
  2. paired difference vs the first (baseline) model on the names BOTH named,
     with 95% bootstrap CIs (names resampled), per app and pooled;
  3. strict exact match over the union of names any model named (a name a model
     skipped counts as wrong), so a model can't look better by naming less;
  4. by identifier kind, by language group, and by string-literal leakage;
  5. agreement between models and the "either is right" oracle.

    python tools/compare_models.py --full <dir> \
        --models qwen2_5-coder_32b qwen3_6_27b qwen3-coder_30b --out docs/model_comparison.md
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from summarize_final import STRING_LITERAL
from summarize_full import APPS

TAG = "B2_r1"


def load(run: Path) -> dict[tuple, dict] | None:
    f = run / f"per_name_{TAG}.json"
    if not f.exists():
        return None
    per = {(r["class"], r["kind"], r["old"]): r for r in json.loads(f.read_text(encoding="utf-8"))}
    conf = {(r["class"], r["kind"], r["old"]): r.get("confidence")
            for r in json.loads((run / f"renames_{TAG}.json").read_text(encoding="utf-8"))}
    for k, r in per.items():
        r["confidence"] = conf.get(k)
    return per


BINS = [(0.0, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 1.0), (1.0, 1.01)]


def calibration(rs: list[dict]) -> tuple[list[tuple], float]:
    """Exact-match rate per stated-confidence bin, and the expected calibration
    error (mean |confidence - accuracy| over bins, weighted by bin size)."""
    rows, ece, n = [], 0.0, 0
    rs = [r for r in rs if r["confidence"] is not None]
    for lo, hi in BINS:
        b = [r for r in rs if lo <= r["confidence"] < hi]
        if not b:
            continue
        acc = st.mean(float(r["new"] == r["truth"]) for r in b)
        conf = st.mean(r["confidence"] for r in b)
        rows.append((lo, hi, len(b), conf, acc))
        ece += len(b) * abs(conf - acc); n += len(b)
    return rows, ece / n if n else 0.0


def literals_of(run: Path) -> dict[str, str]:
    """Obfuscated class FQN -> all string-literal text of its decompiled file."""
    src = run / "skeleton" / "sources"
    if not src.exists():
        src = run / "skeleton"
    out = {}
    for f in src.rglob("*.java"):
        fqn = ".".join(f.relative_to(src).with_suffix("").parts)
        out[fqn] = " ".join(STRING_LITERAL.findall(f.read_text(encoding="utf-8", errors="replace")))
    return out


def boot_ci(d: list[float], n_boot: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    if not d:
        return 0.0, 0.0, 0.0
    try:
        import numpy as np
        a = np.asarray(d, dtype=float)
        rng = np.random.default_rng(seed)
        means = a[rng.integers(0, len(a), size=(n_boot, len(a)))].mean(axis=1)
        lo, hi = np.percentile(means, [2.5, 97.5])
        return float(a.mean()), float(lo), float(hi)
    except ImportError:
        rng = random.Random(seed)
        boots = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(n_boot))
        return sum(d) / len(d), boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", required=True)
    ap.add_argument("--models", nargs="+", required=True, help="model tags; the first is the baseline")
    ap.add_argument("--labels", nargs="+", help="display names, same order as --models")
    ap.add_argument("--exclude", nargs="*", default=[],
                    help="app display names to leave out of an extra pooled row (robustness check, "
                         "e.g. an app the model may have memorized)")
    ap.add_argument("--out", default="docs/model_comparison.md")
    args = ap.parse_args()
    full, models = Path(args.full), args.models
    label = dict(zip(models, args.labels or models))
    base = models[0]

    rows, paired_all, strict_all = [], {m: [] for m in models[1:]}, {m: [] for m in models}
    pooled_exact = {m: [] for m in models}
    kinds = {m: {} for m in models}           # kind -> [hits, n]  (common names)
    leak = {m: {"leaked": [0, 0], "clean": [0, 0]} for m in models}
    groups = {m: {} for m in models}          # lang group -> list of per-app exact on common names
    agree = {m: [0, 0, 0, 0] for m in models[1:]}
    allnames = {m: [] for m in models}       # every scored name, for calibration  # same name, both right, only base, only new
    apps_used = []
    for app, (name, group) in APPS.items():
        runs = {m: full / f"{app}__{m}" for m in models}
        per = {m: load(r) for m, r in runs.items()}
        if any(v is None for v in per.values()):
            continue
        apps_used.append(name)
        common = set.intersection(*(set(v) for v in per.values()))
        union = set.union(*(set(v) for v in per.values()))
        lits = literals_of(runs[base])
        for m in models:
            p = per[m]
            rc_f = runs[m] / "recompile_cmp.json"
            rc = next((e for e in json.loads(rc_f.read_text(encoding="utf-8")) if e["run"] == TAG), None) \
                if rc_f.exists() else None
            ex_c = [float(p[k]["new"] == p[k]["truth"]) for k in common]
            rows.append({
                "app": name, "lang": group, "model": label[m], "names": len(p),
                "similarity": st.mean(r["sim"] for r in p.values()),
                "exact": st.mean(float(r["new"] == r["truth"]) for r in p.values()),
                "exact_common": st.mean(ex_c) if ex_c else 0.0,
                "sim_common": st.mean(p[k]["sim"] for k in common) if common else 0.0,
                "exact_strict": sum(1 for k in union if k in p and p[k]["new"] == p[k]["truth"]) / len(union),
                "coverage": len(p) / len(union),
                "compiling_before": rc["files_compiling_before"] if rc else None,
                "recompile_raw": rc["recompilability_raw"] if rc else None,
                "recompile_safety_net": rc["recompilability_verified"] if rc else None,
            })
            pooled_exact[m] += ex_c
            allnames[m] += list(p.values())
            strict_all[m] += [float(k in p and p[k]["new"] == p[k]["truth"]) for k in union]
            groups[m].setdefault(group, []).append(st.mean(ex_c) if ex_c else 0.0)
            for k in common:
                r = p[k]
                h = kinds[m].setdefault(k[1], [0, 0])
                h[0] += r["new"] == r["truth"]; h[1] += 1
                lk = "leaked" if r["truth"] in lits.get(k[0], "") else "clean"
                leak[m][lk][0] += r["new"] == r["truth"]; leak[m][lk][1] += 1
        for m in models[1:]:
            b, n = per[base], per[m]
            de = [float(n[k]["new"] == n[k]["truth"]) - float(b[k]["new"] == b[k]["truth"]) for k in common]
            ds = [n[k]["sim"] - b[k]["sim"] for k in common]
            paired_all[m].append((name, group, len(common), boot_ci(de), boot_ci(ds), de, ds))
            for k in common:
                bo, no = b[k]["new"] == b[k]["truth"], n[k]["new"] == n[k]["truth"]
                agree[m][0] += b[k]["new"] == n[k]["new"]
                agree[m][1] += bo and no; agree[m][2] += bo and not no; agree[m][3] += no and not bo

    pct = lambda v: "—" if v is None else f"{v:.1%}"
    sgn = lambda v: f"{v * 100:+.1f}"
    L = [f"# Model comparison (full-app, every class, B2)", "",
         f"Baseline: **{label[base]}**. Apps: {len(apps_used)} ({', '.join(apps_used)}).", "",
         "## 1. Per app", "",
         "| App | Lang | Model | Names scored | Coverage | Similarity | Exact | Exact, strict | Compiling before | After renaming | With safety net |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['app']} | {r['lang']} | {r['model']} | {r['names']:,} | {pct(r['coverage'])} | {r['similarity']:.3f} | "
                 f"{pct(r['exact'])} | {pct(r['exact_strict'])} | {r['compiling_before'] or '—'} | "
                 f"{pct(r['recompile_raw'])} | {pct(r['recompile_safety_net'])} |")
    L += ["", "Coverage: names this model proposed / names any model proposed. Exact, strict: over that union, "
          "a skipped name counts as wrong.", "",
          "## 2. Averages over apps", "",
          "| Model | Similarity | Exact | Exact, strict | After renaming | With safety net |", "|---|---|---|---|---|---|"]
    for m in models:
        rs = [r for r in rows if r["model"] == label[m]]
        mm = lambda k: (st.mean(r[k] for r in rs if r[k] is not None) if any(r[k] is not None for r in rs) else None)
        L.append(f"| {label[m]} | {mm('similarity'):.3f} | {pct(mm('exact'))} | {pct(mm('exact_strict'))} | "
                 f"{pct(mm('recompile_raw'))} | {pct(mm('recompile_safety_net'))} |")
    for idx, m in enumerate(models[1:]):
        L += ["", f"## 3{'abcdefgh'[idx]}. {label[m]} minus {label[base]}, paired on names both named", "",
              "Percentage points, 95% bootstrap CI. Bold: the CI excludes zero.", "",
              "| App | Lang | Names | Δ exact | 95% CI | Δ similarity ×100 | 95% CI |", "|---|---|---|---|---|---|---|"]
        all_de, all_ds, ex_de, ex_ds = [], [], [], []
        for name, group, n, (e, elo, ehi), (s, slo, shi), de, ds in paired_all[m]:
            all_de += de; all_ds += ds
            if name not in args.exclude:
                ex_de += de; ex_ds += ds
            b = lambda v, lo, hi: f"**{sgn(v)}**" if lo > 0 or hi < 0 else sgn(v)
            L.append(f"| {name} | {group} | {n:,} | {b(e, elo, ehi)} | [{sgn(elo)}, {sgn(ehi)}] | "
                     f"{b(s, slo, shi)} | [{sgn(slo)}, {sgn(shi)}] |")
        (e, elo, ehi), (s, slo, shi) = boot_ci(all_de), boot_ci(all_ds)
        L.append(f"| **All apps (pooled)** | | {len(all_de):,} | **{sgn(e)}** | [{sgn(elo)}, {sgn(ehi)}] | "
                 f"**{sgn(s)}** | [{sgn(slo)}, {sgn(shi)}] |")
        if args.exclude:
            (e, elo, ehi), (s, slo, shi) = boot_ci(ex_de), boot_ci(ex_ds)
            L.append(f"| **Pooled without {', '.join(args.exclude)}** | | {len(ex_de):,} | **{sgn(e)}** | "
                     f"[{sgn(elo)}, {sgn(ehi)}] | **{sgn(s)}** | [{sgn(slo)}, {sgn(shi)}] |")
        a = agree[m]
        tot = sum(n for _, _, n, *_ in paired_all[m])
        L += ["", f"Agreement with {label[base]}: same name on {a[0] / tot:.1%} of names. Both right {a[1] / tot:.1%}, "
              f"only {label[base]} right {a[2] / tot:.1%}, only {label[m]} right {a[3] / tot:.1%}; "
              f"either right (oracle) {(a[1] + a[2] + a[3]) / tot:.1%}."]
    L += ["", "## 4. Exact match by identifier kind (names all models named, pooled)", "",
          "| Model | " + " | ".join(sorted(kinds[base])) + " |", "|---|" + "---|" * len(kinds[base])]
    for m in models:
        L.append(f"| {label[m]} | " + " | ".join(f"{kinds[m][k][0] / kinds[m][k][1]:.1%} (n={kinds[m][k][1]:,})"
                                                 for k in sorted(kinds[base])) + " |")
    L += ["", "## 5. By language group (mean of per-app exact match, names all models named)", "",
          "| Model | " + " | ".join(g for g in ("Java", "Mixed", "Kotlin") if g in groups[base]) + " |",
          "|---|" + "---|" * len([g for g in ("Java", "Mixed", "Kotlin") if g in groups[base]])]
    for m in models:
        L.append(f"| {label[m]} | " + " | ".join(f"{st.mean(groups[m][g]):.1%}" for g in ("Java", "Mixed", "Kotlin")
                                                 if g in groups[m]) + " |")
    L += ["", "## 6. Leakage: exact match on names visible in a string literal vs the rest (pooled)", "",
          "| Model | Visible in a literal | Never visible |", "|---|---|---|"]
    for m in models:
        (lh, ln), (ch, cn) = leak[m]["leaked"], leak[m]["clean"]
        L.append(f"| {label[m]} | {lh / ln:.1%} (n={ln:,}) | {ch / cn:.1%} (n={cn:,}) |")

    L += ["", "## 7. Calibration: does the model's stated confidence predict a correct name?", "",
          "Exact match rate per confidence bin (all names each model scored). A calibrated model's "
          "accuracy matches its confidence; ECE = expected calibration error (lower is better).", "",
          "| Model | " + " | ".join(f"conf {lo:.2f}–{min(hi, 1.0):.2f}" if hi <= 1.0 else "conf 1.00" for lo, hi in BINS)
          + " | ECE |", "|---|" + "---|" * (len(BINS) + 1)]
    for m in models:
        cal, ece = calibration(allnames[m])
        cells = {(lo, hi): f"{acc:.0%} (n={n:,})" for lo, hi, n, conf, acc in cal}
        L.append(f"| {label[m]} | " + " | ".join(cells.get(b, "—") for b in BINS) + f" | {ece:.2f} |")
    L += ["", "Using confidence as a filter: keep only names with confidence ≥ 0.95.", "",
          "| Model | Names kept | Exact match on kept names | Exact match on the rest |", "|---|---|---|---|"]
    for m in models:
        rs = [r for r in allnames[m] if r["confidence"] is not None]
        hi = [r for r in rs if r["confidence"] >= 0.95]
        lo = [r for r in rs if r["confidence"] < 0.95]
        acc = lambda xs: st.mean(float(r["new"] == r["truth"]) for r in xs) if xs else 0.0
        L.append(f"| {label[m]} | {len(hi) / len(rs):.0%} ({len(hi):,}) | {acc(hi):.1%} | {acc(lo):.1%} |")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out} and {out.with_suffix('.csv')} ({len(apps_used)} apps, {len(models)} models)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
