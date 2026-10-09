"""Score an ablation run's saved renames against ground truth, offline.

run_ablation writes renames_<setup>[_r<k>].json for every run. This recomputes
semantic similarity and exact-match for each from mapping.txt, so results survive
a run that crashed before writing ablation.json (e.g. the GPU tunnel dropping
during the final scoring step). Exact match needs no model; similarity uses the
local embedding model (same nomic-embed-text Unity used, so values are identical).

Writes <run_dir>/scores.json: one row per saved run.

    python tools/score_from_renames.py --run %TEMP%/final_eval/markor__qwen2_5-coder_32b \
        --mapping %TEMP%/markor_ds/mapping.txt
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.config import LLMOptions
from dex_deob.datasets.mapping import parse_mapping
from dex_deob.phase2_skin.llm_client import build_client
from dex_deob.validation.metrics import ground_truth_pairs, semantic_similarity


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--embed-model", default="nomic-embed-text")
    ap.add_argument("--host", default="http://localhost:11434")
    args = ap.parse_args()

    run = Path(args.run)
    mapping = parse_mapping(Path(args.mapping))
    client = build_client(LLMOptions(backend="ollama", model=args.embed_model,
                                     embed_model=args.embed_model, host=args.host))

    rows = []
    for rf in sorted(run.glob("renames_B*.json")):
        m = re.match(r"renames_(B\d)(?:_r(\d+))?$", rf.stem)
        setup, rep = m.group(1), int(m.group(2) or 1)
        entries = [(r["class"], r["kind"], r["old"], r["new"]) for r in json.loads(rf.read_text(encoding="utf-8"))]
        pairs, missing, synthetic = ground_truth_pairs(entries, mapping)
        sim = semantic_similarity(client, pairs) if pairs else 0.0
        exact = (sum(p == t for p, t in pairs) / len(pairs)) if pairs else 0.0
        rows.append({
            "setup": setup, "repeat": rep,
            "renames_proposed": len(entries), "identifiers_scored": len(pairs),
            "semantic_similarity": round(sim, 4), "exact_match_rate": round(exact, 4),
            "n_without_ground_truth": missing, "n_compiler_generated_excluded": synthetic,
        })
        print(f"{setup}_r{rep}: n={len(pairs):4} sim={sim:.4f} exact={exact:.4f}", flush=True)

    (run / "scores.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"wrote {run / 'scores.json'} ({len(rows)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
