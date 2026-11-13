"""Name EVERY obfuscated class of an app with one setup, resumably.

The final ablation named each app's 25 most identifier-rich classes. This covers
the rest: every class with obfuscated identifiers, largest first, one setup (B2
by default: the best setup; repeats were identical at temperature 0, so one run
is enough).

Built to run unattended on a GPU node: each class's result is appended to
<out>/progress.jsonl the moment it finishes, so a killed or preempted job
resumes where it stopped (rerun the same command). When every class is done it
writes <out>/renames_<setup>_r1.json in run_ablation's format, so
score_from_renames.py, recompile_from_renames.py and summarize_final.py work on
it unchanged. The skeleton is copied into <out> for the same reason.

Sharding: --shard i/n names every n-th class (by size rank, so shards get equal
work) and can run as n GPU jobs on the same <out> at once. Each shard keeps its own
progress file and lock; every shard reads all progress files, and whichever shard
finds every class done writes the final file (exit 0). A shard that finishes its
part while others are still running exits 4.

    python tools/name_all.py --skeleton <run>/skeleton --out <dir>/markor \
        --host http://127.0.0.1:11434 [--shard 0/4]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.config import ContextOptions, LLMOptions
from dex_deob.context.ast_slicer import AstSlicer
from dex_deob.phase2_skin.llm_client import build_client, recover_class

LOCK_STALE_S = 15 * 60   # far longer than any single class takes

# Same context settings as tools/run_ablation.py.
SETUPS = {
    "B1": ContextOptions(slice_ast=False, inject_sdk_anchors=False),
    "B2": ContextOptions(slice_ast=True, inject_sdk_anchors=False),
    "B3": ContextOptions(slice_ast=True, inject_sdk_anchors=True),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skeleton", required=True, help="JADX output dir (contains sources/)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--setup", default="B2", choices=sorted(SETUPS))
    ap.add_argument("--model", default="qwen3.6:27b")
    ap.add_argument("--num-ctx", type=int, default=32768, dest="num_ctx")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--backend", default="ollama", help="echo = offline stub, for testing")
    ap.add_argument("--no-think", action="store_true", dest="no_think",
                    help="force the reasoning phase off (automatic for qwen3.x)")
    ap.add_argument("--shard", default="0/1", help="i/n: name every n-th class starting at i (0-based)")
    args = ap.parse_args()
    shard_i, shard_n = (int(x) for x in args.shard.split("/"))
    assert 0 <= shard_i < shard_n, "--shard must be i/n with 0 <= i < n"
    suffix = "" if shard_n == 1 else f".shard{shard_i}of{shard_n}"

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # One run per app at a time: two GPU jobs given the same app would both append
    # to progress.jsonl. The lock is refreshed after every class; one untouched for
    # LOCK_STALE_S belongs to a job that died, and is taken over.
    lock = out / f".running{suffix}.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_STALE_S:
        print(f"[name_all] {out} is being named by another job "
              f"({lock.read_text(encoding='utf-8').strip()}); skipping", flush=True)
        return 3
    lock.write_text(f"pid {os.getpid()} on {socket.gethostname()}", encoding="utf-8")
    skel = out / "skeleton"
    if not skel.exists():  # shards may start together: copy aside, then rename
        tmp = out / f"skeleton.tmp{os.getpid()}"
        shutil.copytree(args.skeleton, tmp)
        try:
            tmp.rename(skel)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)
    sources = skel / "sources" if (skel / "sources").exists() else skel

    progress = out / f"progress{suffix}.jsonl"

    def load_done() -> dict[str, list]:
        """Classes finished by ANY run or shard (all progress*.jsonl files)."""
        found: dict[str, list] = {}
        for pf in sorted(out.glob("progress*.jsonl")):
            for line in pf.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a line cut short when the job was killed
                if (e.get("setup"), e.get("model")) == (args.setup, args.model):
                    found[e["class"]] = e["renames"]
        return found

    done = load_done()

    # Same class ranking as run_ablation: every class with obfuscated identifiers,
    # most identifiers first.
    ranker = AstSlicer(ContextOptions()).index_dir(sources)
    counts = {f: ranker.identifier_count(f) for f in ranker.classes}
    targets = sorted((f for f, c in counts.items() if c > 0), key=lambda f: counts[f], reverse=True)
    slicer = AstSlicer(SETUPS[args.setup]).index_dir(sources)
    mine = targets[shard_i::shard_n]
    todo = [f for f in mine if f not in done and f in slicer.classes]
    print(f"[name_all] {len(targets)} classes; shard {shard_i}/{shard_n} has {len(mine)}; "
          f"{len(mine) - len(todo)} already done; {len(todo)} to name", flush=True)

    client = build_client(LLMOptions(backend=args.backend, model=args.model, num_ctx=args.num_ctx,
                                     host=args.host, temperature=0.0,
                                     think=False if args.no_think else None))
    if todo:
        try:  # load the model before the first timed request (see run_ablation)
            client.complete('Reply with {"renames": []}', "warm-up")
        except Exception as exc:  # noqa: BLE001
            print(f"[name_all] warm-up failed: {exc}", flush=True)

    failed, times = [], []
    for i, fqn in enumerate(todo, 1):
        sl = slicer.slice(fqn)
        t0 = time.time()
        res = recover_class(client, sl) if sl.identifiers else None
        times.append(time.time() - t0)
        if res is not None and res.error:
            failed.append(fqn)
            print(f"[name_all] {i}/{len(todo)} {fqn}: FAILED {res.error[:150]}", flush=True)
            continue
        renames = [] if res is None else [
            {"class": fqn, "kind": r.identifier.kind.value, "old": r.identifier.name,
             "new": r.new_name, "confidence": r.confidence} for r in res.renames]
        with progress.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"setup": args.setup, "model": args.model, "class": fqn,
                                "identifiers": counts[fqn], "renames": renames}) + "\n")
        done[fqn] = renames
        lock.touch()
        if i % 10 == 0 or i == len(todo):
            left = (len(todo) - i) * sum(times) / len(times)
            print(f"[name_all] {i}/{len(todo)} named ({sum(times) / len(times):.0f}s/class avg, "
                  f"~{left / 3600:.1f} h left)", flush=True)

    lock.unlink(missing_ok=True)
    done = load_done()
    if failed:
        print(f"[name_all] {len(failed)} classes failed; rerun to retry them before the final file is written",
              flush=True)
        return 1
    missing = [f for f in targets if f not in done and f in slicer.classes]
    if missing:
        print(f"[name_all] shard {shard_i}/{shard_n} finished; {len(missing)} classes still with other shards",
              flush=True)
        return 4
    rows = [r for f in targets if f in done for r in done[f]]
    (out / f"renames_{args.setup}_r1.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"[name_all] COMPLETE: {len(rows)} renames over {len(done)} classes -> "
          f"{out / f'renames_{args.setup}_r1.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
