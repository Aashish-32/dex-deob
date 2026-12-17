"""Confidence intervals that resample whole classes instead of single names.

Names in one class are related (a model that misreads a class tends to misname all
its members), so resampling names one by one makes the 95% intervals too narrow.
This script repeats the paired comparisons with a cluster bootstrap: each resample
draws classes (top-level class, inner classes included) with replacement, within
each app, and recomputes the exact-match difference over all their names.

  1. model comparison (full-app runs, per_name_B2_r1.json), per app and pooled;
  2. the context ablation (renames_B*_r1.json + mapping.txt), per app.

Both the name-level and the class-level interval are reported, so the widening is
visible.

  python tools/cluster_ci.py --full <full_eval> --models qwen2_5-coder_32b qwen3_6_27b qwen3-coder_30b \
      --ablation <dir with <app>__qwen2_5-coder_32b> --ablation-data <dir with <app>_ds> --out docs/cluster_ci.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dex_deob.datasets.mapping import parse_mapping  # noqa: E402
from summarize_final import keyed_hits  # noqa: E402
from summarize_full import APPS  # noqa: E402

N_BOOT = 2000
ABLATION_APPS = ["markor", "aegis", "catima", "fnotes", "todo"]


def top_class(fqn: str) -> str:
    return fqn.split("$")[0]


def per_name(run: Path) -> dict[tuple, int] | None:
    f = run / "per_name_B2_r1.json"
    if not f.exists():
        return None
    return {(r["class"], r["kind"], r["old"]): int(r["new"] == r["truth"])
            for r in json.loads(f.read_text(encoding="utf-8"))}


def strata(a: dict, b: dict) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """One stratum: per-name differences b - a, and their class index."""
    keys = sorted(set(a) & set(b))
    cls = {c: i for i, c in enumerate(sorted({top_class(k[0]) for k in keys}))}
    d = np.array([b[k] - a[k] for k in keys], dtype=float)
    ci = np.array([cls[top_class(k[0])] for k in keys])
    return d, ci, np.bincount(ci, minlength=len(cls))


def boot(strats, cluster: bool, seed: int = 0) -> tuple[float, float, float, int, int]:
    """Mean difference over all names in all strata, with a 95% bootstrap CI.
    cluster=False resamples names, cluster=True resamples classes, within each stratum."""
    rng = np.random.default_rng(seed)
    tot = sum(d.sum() for d, _, _ in strats)
    n = sum(len(d) for d, _, _ in strats)
    sums = [np.bincount(ci, weights=d, minlength=len(cnt)) for d, ci, cnt in strats]
    res = np.zeros(N_BOOT)
    for b in range(N_BOOT):
        s = c = 0.0
        for (d, ci, cnt), csum in zip(strats, sums):
            if cluster:
                pick = rng.integers(0, len(cnt), len(cnt))
                s += csum[pick].sum(); c += cnt[pick].sum()
            else:
                pick = rng.integers(0, len(d), len(d))
                s += d[pick].sum(); c += len(d)
        res[b] = s / c
    lo, hi = np.percentile(res, [2.5, 97.5])
    return 100 * tot / n, 100 * lo, 100 * hi, n, sum(len(cnt) for _, _, cnt in strats)


def fmt(m, lo, hi) -> str:
    s = f"{m:+.1f} [{lo:+.1f}, {hi:+.1f}]"
    return f"**{s}**" if lo > 0 or hi < 0 else s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", required=True)
    ap.add_argument("--models", nargs="+", required=True, help="model tags; the first is the baseline")
    ap.add_argument("--ablation")
    ap.add_argument("--ablation-data")
    ap.add_argument("--out", default="docs/cluster_ci.md")
    args = ap.parse_args()
    full = Path(args.full)
    base, others = args.models[0], args.models[1:]

    out = ["# Class-level confidence intervals", "",
           "Paired exact-match differences (percentage points) with two 95% bootstrap intervals: "
           "resampling single names (as in RESULTS.md) and resampling whole classes within each app "
           f"({N_BOOT} resamples). Bold: the interval excludes zero.", ""]
    for m in others:
        out += [f"## {m} minus {base}", "",
                "| App | Names | Classes | Δ exact | 95% CI, names resampled | 95% CI, classes resampled |",
                "|---|---|---|---|---|---|"]
        pooled = []
        for app, (name, _) in APPS.items():
            runs = [per_name(full / f"{app}__{t}") for t in args.models]
            if any(r is None for r in runs):
                continue
            common = set.intersection(*(set(r) for r in runs))
            a = {k: v for k, v in runs[0].items() if k in common}
            b = {k: v for k, v in runs[args.models.index(m)].items() if k in common}
            st = strata(a, b)
            pooled.append(st)
            mn, lo, hi, n, k = boot([st], cluster=False)
            _, clo, chi, _, _ = boot([st], cluster=True)
            out.append(f"| {name} | {n:,} | {k:,} | {mn:+.1f} | {fmt(mn, lo, hi)} | {fmt(mn, clo, chi)} |")
        mn, lo, hi, n, k = boot(pooled, cluster=False)
        _, clo, chi, _, _ = boot(pooled, cluster=True)
        out += [f"| **All apps (pooled)** | {n:,} | {k:,} | {mn:+.1f} | {fmt(mn, lo, hi)} | {fmt(mn, clo, chi)} |", ""]

    if args.ablation:
        abl, dat = Path(args.ablation), Path(args.ablation_data or args.ablation)
        out += ["## Context ablation (25 largest classes, qwen2.5-coder:32b)", "",
                "| App | Step | Names | Classes | Δ exact | 95% CI, names resampled | 95% CI, classes resampled |",
                "|---|---|---|---|---|---|---|"]
        for app in ABLATION_APPS:
            run = abl / f"{app}__qwen2_5-coder_32b"
            mp = dat / f"{app}_ds" / "mapping.txt"
            if not run.exists():  # layout of results/final_eval_raw.tar.xz
                run, mp = abl / app / "run", abl / app / "dataset" / "mapping.txt"
            if not run.exists() or not mp.exists():
                continue
            mapping = parse_mapping(mp)
            # Repeats are identical at temperature 0, except where a class timed out
            # (RESULTS.md §1): use the most complete repeat of each setup.
            hits = {}
            for s_ in ("B1", "B2", "B3"):
                reps = [keyed_hits(run, mapping, f"{s_}_r{k}") for k in (1, 2, 3)
                        if (run / f"renames_{s_}_r{k}.json").exists()]
                hits[s_] = max(reps, key=len)
            for lab, x, y in (("B2 − B1", "B1", "B2"), ("B3 − B2", "B2", "B3"), ("B3 − B1", "B1", "B3")):
                st = strata(hits[x], hits[y])
                mn, lo, hi, n, k = boot([st], cluster=False)
                _, clo, chi, _, _ = boot([st], cluster=True)
                out.append(f"| {APPS[app][0]} | {lab} | {n:,} | {k:,} | {mn:+.1f} | {fmt(mn, lo, hi)} | {fmt(mn, clo, chi)} |")
        out.append("")

    Path(args.out).write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
