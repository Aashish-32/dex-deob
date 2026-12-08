"""Re-apply the compiler-generated-name rule to saved per-name scores, offline.

score_from_renames.py writes per_name_<run>.json (every scored identifier with its
predicted name, true name and similarity) and scores.json. When the rule for which
true names count as compiler-generated changes (metrics.is_compiler_generated),
this filters each per_name file with the current rule and recomputes the matching
scores.json rows from it. Similarity is already stored per name, so no embedding
model is needed. The rule only ever removes names, so filtering is enough.

The first time it changes a file it keeps the original next to it as *.orig.json.

    python tools/rescore_per_name.py --run <full_eval>/markor__qwen3_6_27b --mapping <markor_ds>/mapping.txt
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.datasets.mapping import parse_mapping
from dex_deob.validation.metrics import true_name


def _backup(path: Path) -> None:
    orig = path.with_name(path.stem + ".orig.json")
    if not orig.exists():
        orig.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, action="append", help="run directory (repeatable)")
    ap.add_argument("--mapping", required=True)
    args = ap.parse_args()
    mapping = parse_mapping(Path(args.mapping))

    for run in map(Path, args.run):
        scores_f = run / "scores.json"
        scores = json.loads(scores_f.read_text(encoding="utf-8")) if scores_f.exists() else []
        changed = False
        for pf in sorted(run.glob("per_name_B*.json")):
            if pf.stem.endswith(".orig"):
                continue
            m = re.match(r"per_name_(B\d)(?:_r(\d+))?$", pf.stem)
            if not m:
                continue
            setup, rep = m.group(1), int(m.group(2) or 1)
            rows = json.loads(pf.read_text(encoding="utf-8"))
            kept = [r for r in rows if not true_name(mapping, r["class"], r["kind"], r["old"])[1]]
            removed = len(rows) - len(kept)
            row = next((s for s in scores if s["setup"] == setup and s["repeat"] == rep), None)
            print(f"{run.name} {setup}_r{rep}: {len(rows)} -> {len(kept)} names ({removed} compiler-generated)")
            if not removed:
                continue
            _backup(pf)
            pf.write_text(json.dumps(kept), encoding="utf-8")
            if row is not None:
                row["identifiers_scored"] = len(kept)
                row["semantic_similarity"] = round(sum(r["sim"] for r in kept) / len(kept), 4) if kept else 0.0
                row["exact_match_rate"] = round(sum(r["new"] == r["truth"] for r in kept) / len(kept), 4) if kept else 0.0
                row["n_compiler_generated_excluded"] = row.get("n_compiler_generated_excluded", 0) + removed
                changed = True
        if changed:
            _backup(scores_f)
            scores_f.write_text(json.dumps(scores, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
