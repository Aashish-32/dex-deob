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

Installed tools: JADX 1.5.6 CLI (`%LOCALAPPDATA%\Programs\jadx\bin`, on PATH),
Microsoft OpenJDK 21 (`javac`), Android SDK (`%LOCALAPPDATA%\Android\Sdk`: android.jar,
R8 in build-tools, platform-tools), Ollama with `llama3:8b` (default naming model) and
`nomic-embed-text` (similarity metric).

Legend: ✅ working · 🟡 scaffolded (runs, needs hardening) · ⬜ not started

| Stage | Module | State | Notes |
|---|---|---|---|
| Phase 1 · Skeleton | `phase1_skeleton/jadx_runner.py` | 🟡 | Shells out to JADX; needs JADX on PATH. Untested against a real APK yet. |
| Context · indexing | `context/ast_slicer.py` | 🟡 | Regex-based indexing works without deps; `javalang` backend path is stubbed to fall through. Call graph is an approximation. **Known bug (real-data):** the field regex also matches method-body locals (`Mac mac`, `Throwable th`), yielding false-positive renames — fix by extracting from javalang AST nodes. |
| Context · SDK anchors | `context/sdk_anchors.py` | ✅ | Prefix + notable-name detection. |
| Context · naming | `context/naming.py` | ✅ | R8 name heuristic. |
| Phase 2 · prompt | `phase2_skin/prompt.py` | ✅ | Minimal sliced prompt. |
| Phase 2 · schema | `phase2_skin/schema.py` | ✅ | Strict JSON parse + validation. |
| Phase 2 · LLM | `phase2_skin/llm_client.py` | 🟡 | Ollama + echo backends; OpenAI not wired. Ollama path untested against a live server. |
| Re-assembly | `reassembly/renamer.py` | 🟡 | Comment/string-aware rewrite (javalang token path verified). Renames the output file when its public class is renamed. **Private** members are scoped per owning class; class + non-private members stay global (see below). |
| Validation · compile | `validation/compiler.py` | 🟡 | Needs JDK. Per-file `javac`. |
| Validation · metrics | `validation/metrics.py` | 🟡 | Cosine over embeddings; needs an embed model for real numbers. |
| Dataset · mapping | `datasets/mapping.py` | ✅ | Parses R8 mapping.txt (original→obfuscated, inverted). |
| Orchestration | `pipeline.py`, `cli.py` | 🟡 | `run` / `slice` / `eval` wired. |

## Known limitations / next refinements

1. **Scope-correct renaming — partially done.** Private members are now scoped to
   their owning class (keyed by `Identifier.qualifier`), so two unrelated private
   `a` fields in different classes no longer collide. Classes and non-private
   members stay on the global map, because a public/protected member can be called
   from another class and a flat name map must change all call sites together.
   **Remaining:** (a) a private member whose obfuscated name equals its own class
   name is skipped (not renamed) to avoid corrupting the class token — a flat map
   can't tell the two tokens apart; (b) cross-class renaming of public members is
   still global, so two different public `b()` methods can be forced to one name.
   Both need an **AST binding pass** that resolves each identifier token to its
   declaration (javalang AST + a small symbol table), replacing the flat name map.
2. **Call graph is heuristic.** `_callers`/`_callees` use type-name references,
   not resolved method invocations. Upgrade to a real graph via `javalang` or
   tree-sitter once parsing is validated on JADX output.
3. **`javalang` on Python 3.14** — confirm it installs/parses; otherwise pin
   tree-sitter as the backend.
4. **Ablation wiring (B0–B3)** is exposed via `--no-slice`/`--no-anchors` but the
   eval harness that sweeps all four and tabulates is not built yet.
5. **Re-compilability metric** compares compile *counts* between the before/after
   trees (robust to renamed files) rather than pairing per file, so it can't yet
   attribute *which* file broke. A file-rename manifest from the re-assembler would
   restore per-file attribution. Real APKs will also need an `android.jar` on the
   `javac` classpath (`--classpath`), or most files fail to compile for lack of SDK.

## Suggested next step

Vertical-slice smoke test with no external tools:
`python -m dex_deob --backend echo slice ./samples/obfuscated --class a`
then a full `--backend echo run` on the sample once JADX output is faked.
