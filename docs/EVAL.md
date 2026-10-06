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
