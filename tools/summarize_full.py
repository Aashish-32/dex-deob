"""Summarize the full-app evaluation: every class of every app named with B2.

Reads <full>/<app>__<model-tag>/ (scores.json from score_from_renames.py,
recompile.json from recompile_from_renames.py, renames_B2_r1.json, skeleton/)
and each app's R8 mapping, and writes Markdown + CSV tables:
  1. per app: classes, names scored, similarity, exact match, convention-free
     exact match, recompilability raw and with the compiler safety net;
  2. by language group (mean of per-app values);
  3. exact match on names visible in a string literal vs the rest;
  4. exact match by the source language of each class (.java / .kt).

    python tools/summarize_full.py --full <dir> --data %TEMP% --data <dir2> --out docs/full_tables.md
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dex_deob.datasets.mapping import parse_mapping
from dex_deob.validation.metrics import ground_truth_pairs, is_compiler_generated
from summarize_final import convention_free, exact_by_leakage, source_language

APPS = {  # app -> (display name, language group)
    "markor": ("Markor", "Java"), "aegis": ("Aegis", "Java"), "termux": ("Termux", "Java"),
    "simplekeyboard": ("Simple Keyboard", "Java"), "catima": ("Catima", "Mixed"),
    "taskbar": ("Taskbar", "Java"), "fnotes": ("Fossify Notes", "Kotlin"), "todo": ("TODO (Compose)", "Kotlin"),
    "notally": ("Notally", "Kotlin"), "materialfiles": ("Material Files", "Kotlin"),
}
TAG = "B2_r1"


def mapping_path(app: str, data_dirs: list[Path]) -> Path | None:
    for d in data_dirs:
        p = d / f"{app}_ds" / "mapping.txt"
        if p.exists():
            return p
    return None


def by_language(run: Path, mapping, lang: dict[str, str]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for r in json.loads((run / f"renames_{TAG}.json").read_text(encoding="utf-8")):
        truth = (mapping.original_class(r["class"]) if r["kind"] == "class"
                 else mapping.original_member(r["class"], r["old"], r["kind"]))
        if not truth:
            continue
        truth = truth.rsplit(".", 1)[-1]
        if is_compiler_generated(truth):
            continue
        h = out.setdefault(lang.get(r["class"], "?"), [0, 0])
        h[0] += r["new"] == truth
        h[1] += 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", required=True)
    ap.add_argument("--data", action="append", required=True, help="dir holding <app>_ds (repeatable)")
    ap.add_argument("--model-tag", default="qwen2_5-coder_32b")
    ap.add_argument("--out", default="docs/full_tables.md")
    args = ap.parse_args()
    full, data = Path(args.full), [Path(d) for d in args.data]

    rows, leak, langsplit = [], [], []
    for app, (name, group) in APPS.items():
        run = full / f"{app}__{args.model_tag}"
        mp = mapping_path(app, data)
        if not (run / "scores.json").exists() or mp is None:
            continue
        sc = json.loads((run / "scores.json").read_text(encoding="utf-8"))[0]
        rc = json.loads((run / "recompile.json").read_text(encoding="utf-8")) if (run / "recompile.json").exists() else []
        rc = next((e for e in rc if e["run"] == TAG), None)
        mapping = parse_mapping(mp)
        entries = [(r["class"], r["kind"], r["old"], r["new"])
                   for r in json.loads((run / f"renames_{TAG}.json").read_text(encoding="utf-8"))]
        pairs, _, _ = ground_truth_pairs(entries, mapping)
        conv = sum(convention_free(p) == convention_free(t) for p, t in pairs) / len(pairs) if pairs else 0.0
        classes = len({e[0] for e in entries})
        rows.append({
            "app": name, "lang": group, "classes": classes, "names": sc["identifiers_scored"],
            "similarity": sc["semantic_similarity"], "exact": sc["exact_match_rate"], "exact_convention_free": round(conv, 4),
            "compiling_before": rc["files_compiling_before"] if rc else None,
            "recompile_raw": rc["recompilability_raw"] if rc else None,
            "recompile_safety_net": rc["recompilability_verified"] if rc else None,
            "renames_rolled_back": rc["renames_dropped_by_verify"] if rc else None,
            "renames": rc["renames"] if rc else len(entries),
        })
        leak.append((name, group, exact_by_leakage(run, mapping, TAG)))
        langsplit.append((name, group, by_language(run, mapping, source_language(mp))))

    pct = lambda v: "—" if v is None else f"{v:.1%}"
    L = ["# Full-app evaluation (every class, B2, qwen2.5-coder:32b)", "",
         "| App | Lang | Classes named | Names scored | Similarity | Exact | Exact, convention-free | Files compiling before | After renaming | With safety net |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['app']} | {r['lang']} | {r['classes']:,} | {r['names']:,} | {r['similarity']:.3f} | {pct(r['exact'])} | "
                 f"{pct(r['exact_convention_free'])} | {r['compiling_before'] or '—'} | {pct(r['recompile_raw'])} | {pct(r['recompile_safety_net'])} |")
    tot_names = sum(r["names"] for r in rows)
    L += ["", f"Total: {len(rows)} apps, {sum(r['classes'] for r in rows):,} classes, {tot_names:,} names scored.", "",
          "## By language group (mean of per-app values)", "",
          "| Group | Apps | Similarity | Exact | Exact, convention-free | After renaming | With safety net |", "|---|---|---|---|---|---|---|"]
    for g in ("Java", "Mixed", "Kotlin"):
        rs = [r for r in rows if r["lang"] == g]
        if not rs:
            continue
        m = lambda k: st.mean(r[k] for r in rs if r[k] is not None) if any(r[k] is not None for r in rs) else None
        L.append(f"| {g} | {len(rs)} | {m('similarity'):.3f} | {pct(m('exact'))} | {pct(m('exact_convention_free'))} | "
                 f"{pct(m('recompile_raw'))} | {pct(m('recompile_safety_net'))} |")
    L += ["", "## Exact match vs string-literal leakage", "",
          "| App | Lang | Names visible in a literal | Exact on those | Exact on the rest |", "|---|---|---|---|---|"]
    for name, group, lk in leak:
        (lh, ln), (ch, cn) = lk["leaked"], lk["clean"]
        L.append(f"| {name} | {group} | {ln}/{ln + cn} ({ln / (ln + cn):.1%}) | {pct(lh / ln if ln else None)} | {pct(ch / cn if cn else None)} |")
    L += ["", "## Exact match by source language of the class", "",
          "| App | Lang | .java classes | .kt classes |", "|---|---|---|---|"]
    for name, group, sp in langsplit:
        cell = lambda k: f"{sp[k][0] / sp[k][1]:.1%} (n={sp[k][1]})" if k in sp and sp[k][1] else "—"
        L.append(f"| {name} | {group} | {cell('java')} | {cell('kt')} |")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out} and {out.with_suffix('.csv')} ({len(rows)} apps)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
