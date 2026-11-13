"""Score an ablation run's saved renames against ground truth, offline.

run_ablation writes renames_<setup>[_r<k>].json for every run. This recomputes
semantic similarity and exact-match for each from mapping.txt, so results survive
a run that crashed before writing ablation.json (e.g. the GPU tunnel dropping
during the final scoring step). Exact match needs no model; similarity uses an
embedding model (nomic-embed-text, the same one the eval used, so values match).

For speed, every unique name needed across ALL this app's runs is embedded once,
concurrently (the work is network-bound over the SSH tunnel to the GPU), then each
run's similarity is computed from that cache with no further model calls.

Writes <run_dir>/scores.json: one row per saved run, and per_name_<run>.json: every
scored identifier with its predicted name, true name and similarity.

    python tools/score_from_renames.py --run %TEMP%/final_eval/markor__qwen2_5-coder_32b \
        --mapping %TEMP%/markor_ds/mapping.txt --host http://localhost:11445
"""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.config import LLMOptions
from dex_deob.datasets.mapping import parse_mapping
from dex_deob.phase2_skin.llm_client import build_client
from dex_deob.validation.metrics import _cosine, ground_truth_pairs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--embed-model", default="nomic-embed-text")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    run = Path(args.run)
    mapping = parse_mapping(Path(args.mapping))
    client = build_client(LLMOptions(backend="ollama", model=args.embed_model,
                                     embed_model=args.embed_model, host=args.host, timeout_s=120))

    # Resolve every run to its (predicted, truth) pairs first.
    run_pairs: dict[str, tuple] = {}
    needed: set[str] = set()
    for rf in sorted(run.glob("renames_B*.json")):
        m = re.match(r"renames_(B\d)(?:_r(\d+))?$", rf.stem)
        setup, rep = m.group(1), int(m.group(2) or 1)
        entries = [(r["class"], r["kind"], r["old"], r["new"]) for r in json.loads(rf.read_text(encoding="utf-8"))]
        pairs, missing, synthetic = ground_truth_pairs(entries, mapping)
        # The same resolution, one entry at a time, keeps each pair's identifier key
        # for the per-name file (paired comparisons across models or setups).
        keyed = []
        for e in entries:
            p, _, _ = ground_truth_pairs([e], mapping)
            if p:
                keyed.append(((e[0], e[1], e[2]), *p[0]))
        run_pairs[rf.stem] = (setup, rep, entries, pairs, missing, synthetic, keyed)
        for pred, truth in pairs:
            if pred != truth:                 # exact matches score 1.0 without embedding
                needed.add(pred); needed.add(truth)

    # Embed the unique name set once, concurrently.
    names = sorted(needed)
    print(f"embedding {len(names)} unique names across {len(run_pairs)} runs ...", flush=True)
    emb: dict[str, list[float]] = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for name, vec in zip(names, pool.map(client.embed, names)):
            emb[name] = vec

    rows = []
    for stem, (setup, rep, entries, pairs, missing, synthetic, keyed) in run_pairs.items():
        per_name = [{"class": k[0], "kind": k[1], "old": k[2], "new": p, "truth": t,
                     "sim": 1.0 if p == t else round(_cosine(emb[p], emb[t]), 4)} for k, p, t in keyed]
        (run / f"per_name_{stem.removeprefix('renames_')}.json").write_text(json.dumps(per_name), encoding="utf-8")
        if pairs:
            sims = [1.0 if p == t else _cosine(emb[p], emb[t]) for p, t in pairs]
            sim = sum(sims) / len(sims)
            exact = sum(p == t for p, t in pairs) / len(pairs)
        else:
            sim = exact = 0.0
        rows.append({
            "setup": setup, "repeat": rep,
            "renames_proposed": len(entries), "identifiers_scored": len(pairs),
            "semantic_similarity": round(sim, 4), "exact_match_rate": round(exact, 4),
            "n_without_ground_truth": missing, "n_compiler_generated_excluded": synthetic,
        })
        print(f"{setup}_r{rep}: n={len(pairs):4} sim={sim:.4f} exact={exact:.4f}", flush=True)

    rows.sort(key=lambda r: (r["setup"], r["repeat"]))
    (run / "scores.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"wrote {run / 'scores.json'} ({len(rows)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
