"""End-to-end orchestration of the two-phase pipeline.

    input  -> [Phase 1 JADX] -> skeleton Java
           -> [Context]       -> per-class slices
           -> [Phase 2 LLM]   -> rename map
           -> [Re-assembly]   -> skin Java
           (-> [Validation]   -> metrics, run separately via `eval`)
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import Config
from .context.ast_slicer import AstSlicer
from .phase1_skeleton.jadx_runner import JadxRunner
from .phase2_skin.llm_client import build_client, recover_class
from .reassembly.renamer import Renamer
from .types import ClassResult, Rename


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

        # --- Phase 1: Skeleton -------------------------------------------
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

        results: list[ClassResult] = []
        for i, (fqn, _) in enumerate(ranked, 1):
            if cfg.verbose and (i == 1 or i % 10 == 0 or i == len(ranked)):
                self._log(f"      naming {i}/{len(ranked)}: {fqn}")
            res = recover_class(client, slicer.slice(fqn))
            if res.error:
                self._log(f"      ! {fqn}: {res.error}")
            results.append(res)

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


def run_pipeline(config: Config) -> list[Rename]:
    return Pipeline(config).run()
