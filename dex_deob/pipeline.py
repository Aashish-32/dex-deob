"""End-to-end orchestration of the two-phase pipeline.

    input  -> [Phase 1 JADX] -> skeleton Java
           -> [Context]       -> per-class slices
           -> [Phase 2 LLM]   -> rename map
           -> [Re-assembly]   -> skin Java
           (-> [Validation]   -> metrics, run separately via `eval`)
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .config import Config
from .context.ast_slicer import AstSlicer
from .phase1_skeleton.jadx_runner import JadxRunner
from .phase2_skin.llm_client import build_client, check_model, recover_class
from .reassembly.renamer import Renamer
from .types import ClassResult, Identifier, IdentifierKind, Rename


class Pipeline:
    def __init__(self, config: Config) -> None:
        self.cfg = config

    def _log(self, *args) -> None:
        if self.cfg.verbose:
            print(*args)

    def run(self, input_path: Path | None = None) -> list[Rename]:
        cfg = self.cfg
        input_path = Path(input_path or cfg.input_path)
        cfg.out_dir.mkdir(parents=True, exist_ok=True)
        cfg.work_dir.mkdir(parents=True, exist_ok=True)

        # Fail fast if the model isn't there, before minutes of decompiling.
        check_model(cfg.llm)

        # Resume: every named class is appended to work/progress.jsonl as soon as
        # it finishes, so a crash or dropped connection mid-run loses at most one
        # class. A rerun with the same input and model settings skips what's done.
        progress = cfg.work_dir / "progress.jsonl"
        run_key = self._run_key(input_path)
        if cfg.fresh and progress.exists():
            progress.unlink()
        done = self._load_progress(progress, run_key)

        # --- Phase 1: Skeleton -------------------------------------------
        sources = cfg.skeleton_dir / "sources"
        if done and any(sources.rglob("*.java")):
            skeleton = sources
            self._log("[1/4] JADX: reusing the decompiled skeleton from the interrupted run")
        else:
            self._log("[1/4] JADX: decompiling", input_path)
            skeleton = JadxRunner(cfg.jadx_bin, cfg.verbose).decompile(input_path, cfg.skeleton_dir)

        # --- Context: index + slice --------------------------------------
        self._log("[2/4] Context: indexing + slicing", skeleton)
        slicer = AstSlicer(cfg.context).index_dir(skeleton)
        self._log(f"      indexed {len(slicer.classes)} classes")

        # --- Phase 2: Skin -----------------------------------------------
        self._log(f"[3/4] LLM ({cfg.llm.backend}:{cfg.llm.model}): recovering names")
        client = build_client(cfg.llm)
        # Rank classes by obfuscated-identifier count (cheap, no call graph), then
        # full-slice only the ones we will actually name. On a real app with
        # thousands of decompiled classes this avoids an O(n^2) slice of everything.
        counts = [(fqn, slicer.identifier_count(fqn)) for fqn in slicer.classes]
        ranked = sorted(((f, c) for f, c in counts if c > 0), key=lambda t: t[1], reverse=True)
        if cfg.max_classes is not None:
            ranked = ranked[: cfg.max_classes]
        self._log(f"      {len(ranked)} classes to name (of {len(slicer.classes)} indexed)")

        resumed = sum(1 for fqn, _ in ranked if fqn in done)
        if resumed:
            print(f"Resuming: {resumed} of {len(ranked)} classes already named "
                  f"(pass --fresh to start over).", flush=True)

        results: list[ClassResult] = []
        timings: list[float] = []
        for i, (fqn, _) in enumerate(ranked, 1):
            if fqn in done:
                results.append(done[fqn])
                continue
            t0 = time.time()
            res = recover_class(client, slicer.slice(fqn))
            timings.append(time.time() - t0)
            results.append(res)
            if res.error:
                print(f"  [{i}/{len(ranked)}] {fqn}: FAILED ({res.error[:120]}); "
                      "it will be retried on the next run", flush=True)
                continue
            self._save_progress(progress, run_key, res)
            left = sum(1 for f, _ in ranked[i:] if f not in done)
            eta = _fmt_duration(left * sum(timings) / len(timings))
            print(f"  [{i}/{len(ranked)}] {fqn}: {len(res.renames)} renames "
                  f"({timings[-1]:.0f}s, about {eta} left)", flush=True)

        all_renames = [r for res in results for r in res.renames]
        self._dump_renames(results)
        self._log(f"      proposed {len(all_renames)} renames across {len(results)} classes")

        # --- Re-assembly -------------------------------------------------
        self._log("[4/4] Re-assembly: applying renames ->", cfg.skin_dir)
        renamer = Renamer(cfg.confidence_threshold)
        if cfg.verify_compile:
            n, dropped = renamer.apply_verified(skeleton, cfg.skin_dir, all_renames, cfg.classpath, cfg.javac_bin)
            self._log(f"      wrote {n} files; compiler check rolled back {len(dropped)} renames")
            dropped_keys = {(r.identifier.qualifier, r.identifier.kind, r.identifier.name) for r in dropped}
            for res in results:
                res.renames = [r for r in res.renames
                               if (r.identifier.qualifier, r.identifier.kind, r.identifier.name) not in dropped_keys]
            self._dump_renames(results)
            all_renames = [r for res in results for r in res.renames]
        else:
            n = renamer.apply(skeleton, cfg.skin_dir, all_renames)
            self._log(f"      wrote {n} files")

        return all_renames

    def _run_key(self, input_path: Path) -> str:
        """Identifies a run's input and naming settings; progress from a run with a
        different key (other APK, model or context options) is never reused."""
        cfg, st = self.cfg, Path(input_path).stat()
        return json.dumps([Path(input_path).name, st.st_size, int(st.st_mtime), cfg.llm.backend,
                           cfg.llm.model, cfg.llm.num_ctx, cfg.llm.think, cfg.context.slice_ast,
                           cfg.context.inject_sdk_anchors, cfg.context.parser])

    def _load_progress(self, path: Path, run_key: str) -> dict[str, ClassResult]:
        done: dict[str, ClassResult] = {}
        if not path.exists():
            return done
        stale = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue  # a line cut short by a crash
            if e.get("run") != run_key:
                stale += 1
                continue
            done[e["class"]] = ClassResult(e["class"], [
                Rename(Identifier(IdentifierKind(r["kind"]), r["old"], r.get("qualifier", e["class"]), r.get("private", False)),
                       r["new"], r["confidence"]) for r in e["renames"]])
        if stale:
            print(f"Ignoring {stale} saved classes from a run with a different input or settings.", flush=True)
        return done

    def _save_progress(self, path: Path, run_key: str, res: ClassResult) -> None:
        entry = {"run": run_key, "class": res.target_class, "renames": [
            {"kind": r.identifier.kind.value, "old": r.identifier.name, "new": r.new_name,
             "confidence": r.confidence, "qualifier": r.identifier.qualifier,
             "private": r.identifier.private} for r in res.renames]}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def _dump_renames(self, results: list[ClassResult]) -> None:
        out = self.cfg.work_dir / "renames.json"
        payload = {
            res.target_class: [
                {
                    "old": r.identifier.name,
                    "new": r.new_name,
                    "kind": r.identifier.kind.value,
                    "confidence": r.confidence,
                }
                for r in res.renames
            ]
            for res in results
        }
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _fmt_duration(seconds: float) -> str:
    m = int(seconds // 60)
    return f"{m // 60}h{m % 60:02d}m" if m >= 60 else f"{m}m" if m else f"{int(seconds)}s"


def run_pipeline(config: Config) -> list[Rename]:
    return Pipeline(config).run()
