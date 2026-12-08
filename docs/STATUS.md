# Implementation status

**Complete.** The pipeline runs end to end on real R8-obfuscated Android apps and has
been evaluated on every class of ten of them ([RESULTS.md](RESULTS.md)). The story of each stage,
including what broke, is in [JOURNEY.md](JOURNEY.md).

| Stage | Module | State | Notes |
|---|---|---|---|
| Phase 1 · Skeleton | `phase1_skeleton/jadx_runner.py` | ✅ | JADX 1.5.6, `--rename-flags none`, Kotlin-metadata renaming disabled (prevents ground-truth leakage) |
| Context · extraction | `context/ast_slicer.py`, `context/ts_backend.py` | ✅ | tree-sitter (error-tolerant on mangled real code); javalang fallback. Leak stripping: `@DebugMetadata`, Hilt metadata, Compose traces |
| Context · slicing | `context/ast_slicer.py` | ✅ | Callers/callees via imports and `new`, caller call-site snippets injected |
| Context · SDK anchors | `context/sdk_anchors.py` | ✅ | Framework references R8 can't rename |
| Phase 2 · LLM | `phase2_skin/` | ✅ | Ollama and OpenAI-compatible backends; strict JSON schema; `--no-think`; configurable context window |
| Re-assembly | `reassembly/renamer.py`, `reassembly/ast_renamer.py` | ✅ | Scope-aware AST rename: FQN-keyed classes resolved per file through package and imports, members by receiver type, enum constants, static members via class paths, field chains, bare static fields (Java scoping), inherited members and `super` calls, private-member visibility, one name per override group. Collision guard. Compiler safety net (`apply_verified`) rolls back classes that break |
| Validation · compile | `validation/compiler.py` | ✅ | Batch javac with the app's libraries + `R.jar`; two-pass (syntax, then type-check); sentinel completeness check; chunked bisection fallback when javac crashes |
| Validation · metrics | `validation/metrics.py` | ✅ | Per-identifier pairs from a robust R8 mapping parser; compiler-generated names excluded (incl. Kotlin lambda/coroutine members and `INSTANCE`/`Companion`, in context); embedding similarity + exact match |
| Datasets | `tools/prepare_real_app.py`, `tools/build_dataset.py` | ✅ | Cloned app → build → obfuscate the app's classes → DEX + mapping + classpath |
| Evaluation | `tools/run_ablation.py`, `scripts/run_final_eval.ps1`, `tools/name_all.py`, `scripts/unity_name_all.sbatch` | ✅ | B0–B3 × repeats; every class of an app on one GPU job, resumable per class, per-app lock |
| Offline scoring | `tools/score_from_renames.py`, `tools/recompile_from_renames.py`, `tools/rescore_per_name.py` | ✅ | Recompute similarity and recompilability from saved renames; re-apply the compiler-generated-name rule to saved per-name scores |
| Report | `tools/summarize_final.py`, `tools/summarize_full.py` | ✅ | All tables in RESULTS.md, incl. bootstrap CIs and leakage/convention splits |

Tests: `python -m pytest` (31 passing).

## Known limitations

1. **Safety-net rollback is per class.** It's coarse: on Markor it rolls back 85 of
   870 renames to fix 2 files. Per-identifier rollback would keep more names.
2. **Package/class ambiguity.** A qualifier like `c.d`, where `c` is both a package
   and a class, isn't resolved; the safety net handles it.
3. **Recompilability counts only files that compiled before renaming.** Many
   decompiled Kotlin files aren't valid Java (Fossify: 37 of 131 compile even before
   renaming).
4. **Ground truth needs our own R8 build.** Stock release builds keep most app class
   names, so evaluation obfuscates the app's compiled classes under minimal rules
   (docs/REALAPPS.md). On arbitrary APKs the tool still runs, but only
   recompilability can be measured.
5. **Evaluation scope.** Three models compared at full scale (RESULTS.md §9; `qwen3.6:27b` best and now the default), the ablation with one; ten apps at full scale, five in the ablation (25 classes each). See RESULTS.md §7.

## Code freezes

| Tag | Used for |
|---|---|
| `eval-v3` | Naming runs of the final evaluation |
| `eval-v4` | Ablation recompilability numbers and report tables (re-assembler fixes + offline tooling) |
| `eval-v5` | Full-app evaluation, every class of 10 apps (more re-assembler fixes, `name_all.py`) |
| `eval-v6` | Full-app recompilation numbers after rejecting Java reserved words as names |
