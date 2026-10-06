# Evaluation log

## Run 1 — first real R8-obfuscated DEX (2026-10-06)

**Setup.** 4-class sample (`samples/app_src`) built with R8 via `tools/build_dataset.py`
→ `classes.dex` + `mapping.txt`. Decompiled with JADX, named by `llama3:8b` (Ollama),
re-assembled, validated with `javac`.

Reproduce:

```bash
python tools/build_dataset.py --src samples/app_src --rules samples/r8-rules.pro --out out/ds
python -m dex_deob run out/ds/classes.dex --out out/run --model llama3:8b
python -m dex_deob eval --out out/run --mapping out/ds/mapping.txt
```

**R8 obfuscation produced:** `CryptoUtil→a.a`, `NetworkManager→a.b`, `UserSession→a.c`,
members collapsed to `a`/`b`/`c` (note R8 reuses the same letters across scopes — a
class `b` whose own method is also `b`).

**Results.**

| Metric | Value |
|---|---|
| Recompilability rate | **1.0** (3/3 files compile after renaming) |
| Semantic similarity | 0.43 (6 identifiers matched to ground truth) |
| Renames proposed | 10 across 3 classes |

**Qualitatively strong recoveries** (obfuscated → predicted vs truth):

| Obfuscated | Predicted | Ground truth |
|---|---|---|
| class `a.a` | `SignatureGenerator` | `CryptoUtil` |
| `a.a#b()` | `generateHmac` | `sign` |
| class `a.b` | `HttpRequestHandler` | `NetworkManager` |
| `a.b#a()` | `buildRequestBody` | `buildBody` |
| `a.b#c()` | `setConnectionTimeout` | `setTimeout` |
| class `a.c` | `AppConfig` | `UserSession` |

**Issues this run exposed** (see STATUS.md "next refinements"):

1. **Locals misread as fields.** `mac` (a `Mac` local) and `th` (JADX's `Throwable`
   catch variable) were proposed as renames. The regex field-matcher in the slicer
   also matches method-body `Type name =` lines. Fix: extract fields/methods from
   javalang's AST nodes, not regex.
2. **Collision guard over-skips.** Because R8 names a class and one of its own members
   with the same letter (`b` / `b`), the guard that prevents a member from corrupting
   its class token also skipped legitimate member renames (e.g. `sendAuthRequest`).
   Fix: AST binding pass that resolves each token's role, so class and member tokens
   are renamed independently even when they share a name.

Both motivate replacing the flat name-map rewrite with an AST-driven, scope-aware pass.

## Run 2 — after the AST binding pass (2026-10-06)

Same dataset and commands, now with AST-based extraction (`ast_slicer._identifiers_ast`)
and the scope-aware AST renamer (`reassembly/ast_renamer.py`).

| Metric | Run 1 (flat) | Run 2 (AST) |
|---|---|---|
| Recompilability rate | 1.0 | **1.0** |
| Semantic similarity | 0.43 | 0.42 (model-bound) |
| False-positive renames (`mac`, `th`, locals) | yes | **none** |

**What the AST pass fixed, verified in the output:**

* **Three-way name collision resolved.** In `a.b`, the class `b`, field `b`
  (timeoutMillis, not proposed by the model), and method `b` (not proposed) are all
  handled independently: class → `ApiTokenRequester`, while field `b` / method `b`
  and every `this.b` stay `b` consistently. The flat map could not do this.
* **Implicit-this call sites renamed.** `a(str)` → `buildJsonRequest(str)` inside the
  renamed method, matching its declaration.
* **Cross-file public-method calls updated** by resolving the receiver's declared
  type: in `Main`, `cVar.getApplicationLabel()` and `aVar.hmacSha256(...)`.
* **Imports fixed without touching the package segment:** `import a.a;` →
  `import a.SHA256Hasher;` (the package `a` is preserved).
* **No false positives:** locals (`str`, `th`, `i`), `f1a`, and SDK calls untouched.

Similarity is model-bound (llama3:8b), not pipeline-bound — e.g. it reads
`UserSession` as `AppConfig`. The win here is correctness/scope, not raw similarity.
