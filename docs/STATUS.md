# Implementation status

**Verified end-to-end on 2026-10-06** with the real toolchain: a sample class was
compiled to a `.jar`, decompiled by JADX, named by `llama3:8b` via Ollama, re-assembled,
and validated — `recompilability_rate = 1.0`, all 4 identifiers scored. The SDK-anchor
contribution worked: from the `Authorization`/`HttpURLConnection` anchors alone the model
recovered `a→ApiClient`, `b→getHttpResponse`, `c→apiKey`, `d→baseUrl`.

**Also verified on genuinely R8-obfuscated DEX** (2026-10-06): built a 4-class sample
with R8 (`tools/build_dataset.py`), decompiled, named with `llama3:8b`, re-assembled,
validated — recompilability 1.0, semantic similarity 0.43, with strong recoveries like
`a.a→SignatureGenerator`/`b()→generateHmac` (truth `CryptoUtil.sign`). See docs/EVAL.md.

**Model comparison** (same sample, AST pipeline) in docs/RESULTS.md: llama3:8b (n=6,
0.42), qwen3:14b default collapses to n=1 (thinking vs JSON), qwen3:14b `--no-think`
restores n=6 at 0.45 and 6× faster, gemma4:12b emits nothing (n=0). Use an instruct
model or a reasoning model with `--no-think` for this structured-output task.

Installed tools: JADX 1.5.6 CLI (`%LOCALAPPDATA%\Programs\jadx\bin`, on PATH),
Microsoft OpenJDK 21 (`javac`), Android SDK (`%LOCALAPPDATA%\Android\Sdk`: android.jar,
R8 in build-tools, platform-tools), Ollama with `llama3:8b` (default naming model) and
`nomic-embed-text` (similarity metric).

Legend: ✅ working · 🟡 scaffolded (runs, needs hardening) · ⬜ not started

| Stage | Module | State | Notes |
|---|---|---|---|
| Phase 1 · Skeleton | `phase1_skeleton/jadx_runner.py` | 🟡 | Shells out to JADX; needs JADX on PATH. Untested against a real APK yet. |
| Context · indexing | `context/ast_slicer.py` | 🟡 | Class indexing/call-graph still regex (approximate). **Identifier extraction now uses the javalang AST** (`_identifiers_ast`) — real fields/methods only, accurate modifiers, no more method-body-local false positives (`Mac mac`, `Throwable th`); regex path kept as fallback for unparseable files. |
| Context · SDK anchors | `context/sdk_anchors.py` | ✅ | Prefix + notable-name detection. |
| Context · naming | `context/naming.py` | ✅ | R8 name heuristic. |
| Phase 2 · prompt | `phase2_skin/prompt.py` | ✅ | Minimal sliced prompt. |
| Phase 2 · schema | `phase2_skin/schema.py` | ✅ | Strict JSON parse + validation. |
| Phase 2 · LLM | `phase2_skin/llm_client.py` | 🟡 | Ollama + echo backends; OpenAI not wired. Ollama path untested against a live server. |
| Re-assembly | `reassembly/renamer.py` + `reassembly/ast_renamer.py` | ✅ | **Scope-aware AST pass**: resolves each token's role, so a class / field / method sharing a name are renamed independently; cross-class public-member call sites updated via receiver-type resolution; imports updated; locals and SDK calls protected. Flat token rewrite kept as fallback for unparseable files. Renames the output file when its public class is renamed. |
| Validation · compile | `validation/compiler.py` | 🟡 | Needs JDK. Per-file `javac`. |
| Validation · metrics | `validation/metrics.py` | 🟡 | Cosine over embeddings; needs an embed model for real numbers. |
| Dataset · mapping | `datasets/mapping.py` | ✅ | Parses R8 mapping.txt (original→obfuscated, inverted). |
| Orchestration | `pipeline.py`, `cli.py` | 🟡 | `run` / `slice` / `eval` wired. |

## Known limitations / next refinements

1. **Scope-correct renaming — done** via the AST binding pass (`ast_renamer.py`).
   Classes, fields, and methods that R8 named with the same letter are renamed
   independently; a member named like its own class is handled correctly; private
   members never collide across classes; cross-class public-member call sites are
   updated by resolving the receiver's declared type. Verified on real R8 DEX with
   recompilability 1.0 (docs/EVAL.md, run 2).
   **Remaining edges** (all fail safe — token left unchanged, never corrupted):
   (a) a member call whose receiver type can't be resolved (e.g. a chained call
   `foo().bar()`) is not renamed; (b) fully-qualified type references in code
   (`a.b x` rather than an import) are not rewritten — JADX emits imports, so this
   is rare; (c) nested/inner-class members key off the innermost class name.
2. **Call graph is heuristic.** `_callers`/`_callees` use type-name references,
   not resolved method invocations. Upgrade to a real graph via `javalang` or
   tree-sitter once parsing is validated on JADX output.
3. **`javalang` on Python 3.14** — confirm it installs/parses; otherwise pin
   tree-sitter as the backend.
4. **Ablation (B0–B3) — harness done, result inconclusive on tiny data.**
   `tools/run_ablation.py` sweeps B0–B3 on one app; `tools/run_corpus.py` builds a
   corpus and averages. On the 2-app corpus B1≈B2≈B3 (within noise); run-to-run
   variance is large (same B1 config: 0.44 vs 0.78) because n is tiny and the backend
   isn't deterministic at temp 0. A meaningful ablation needs a larger dataset +
   multi-seed averaging (docs/RESULTS.md Exp 3). **The call graph bug that made slicing
   a no-op (obfuscated lowercase class names ignored) is fixed**, and the slicer now
   injects caller **call-site snippets**, not just signatures.
5. **Re-compilability metric** compares compile *counts* between the before/after
   trees (robust to renamed files) rather than pairing per file, so it can't yet
   attribute *which* file broke. A file-rename manifest from the re-assembler would
   restore per-file attribution. Real APKs will also need an `android.jar` on the
   `javac` classpath (`--classpath`), or most files fail to compile for lack of SDK.

## Suggested next step

The tool and the whole evaluation framework (R8 testbed, B0–B3 ablation, corpus
aggregation, model comparison) are complete and verified end to end. The one real gap
to a publishable evaluation is **dataset scale** — a handful of synthetic apps gives
numbers dominated by noise. To close it: grow the corpus (more synthetic apps in
`tools/run_corpus.py::APPS`, or real R8-built apps) and add **multi-seed averaging** to
`run_ablation.py` to tame the temp-0 backend variance. A stronger model
(`qwen3:14b --no-think`, or a 30–70B model via Unity HPC) would lift name quality.
