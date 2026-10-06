# Results

Consolidated, report-ready results. For narrative detail per run see [EVAL.md](EVAL.md).

> **Scope / threat to validity.** All numbers below are from **one small synthetic
> sample** — a 4-class app (`Main`, `UserSession`, `NetworkManager`, `CryptoUtil`)
> compiled and obfuscated with **R8** into a single DEX. This is a proof-of-concept
> that the pipeline runs end to end and that the design choices behave as intended;
> it is **not** a benchmark. The proposal targets 15–20 real open-source apps — those
> numbers are future work and should not be inferred from this one sample.

## Experimental setup

| | |
|---|---|
| Input | `samples/app_src` → R8 (`samples/r8-rules.pro`) → `classes.dex` + `mapping.txt` |
| Build | `tools/build_dataset.py` (javac → jar → R8) |
| Decompiler | JADX 1.5.6 |
| Phase 2 models | Ollama: `llama3:8b`, `qwen3:14b`, `gemma4:12b` |
| Embedding (metric) | `nomic-embed-text` |
| Validation | OpenJDK 21 `javac` |
| Ground truth | R8 `mapping.txt` (original ↔ obfuscated for every identifier) |

### Metric definitions

- **Recompilability rate** — fraction of files that still compile with `javac` after
  renaming, counted over files that compiled before. Measures that renaming does not
  break code. (1.0 = no regressions.)
- **Semantic similarity** — mean cosine similarity between each predicted name's
  embedding and its ground-truth name's embedding, averaged over identifiers that
  were matched to a ground-truth entry. Rewards near-synonyms (`authToken`≈`apiKey`).
- **Identifiers scored (n)** — how many predicted names matched a ground-truth entry.
  A proxy for **coverage/recall**: a model that proposes few names has a small n, so
  a high similarity over a tiny n is *not* a good result on its own.

## Experiment 1 — Re-assembler: flat name map vs AST binding pass

Same model (`llama3:8b`), same input. Isolates the effect of the renaming method.

| Re-assembler | Recompilability | Semantic sim | n scored | Local false positives |
|---|---|---|---|---|
| Flat name map (regex extraction) | 1.0 | 0.43 | 6 | **yes** (`mac`, `th`) |
| **AST binding pass** (AST extraction) | **1.0** | 0.42 | 6 | **none** |

**Takeaway.** The AST pass is a **correctness** win, not a similarity win: it removes
false-positive renames (method-body locals misread as fields), and it resolves the
three-way name collision R8 creates (a class `b`, field `b`, and method `b()` renamed
independently) while keeping cross-file call sites and imports consistent — none of
which a flat name map can do. Similarity is unchanged because it is bounded by the
model, not the renamer. See EVAL.md runs 1–2.

## Experiment 2 — Phase 2 model comparison (AST pipeline)

Same input and AST re-assembler; only the naming model changes.

| Model | Params | Type | Recompilability | Semantic sim | n scored | Naming time |
|---|---|---|---|---|---|---|
| `llama3:8b` | 8B | instruct | 1.0 | 0.42 | 6 | ~fast |
| `qwen3:14b` | 14B | reasoning (on) | 1.0 | 0.51 | 1 | 358 s |
| **`qwen3:14b --no-think`** | 14B | reasoning (off) | 1.0 | **0.45** | **6** | **61 s** |
| `gemma4:12b` | 12B | instruct | 1.0 | 0.00 | 0 | 371 s |

**Key finding — for reasoning models, disable thinking under constrained JSON.**
`qwen3:14b` with its default `<think>` phase collapsed to **n=1** (named one class,
empty maps for the rest): the reasoning phase conflicts with Ollama's constrained-JSON
(`format`) decoding. Disabling it (`--no-think`, which sets Ollama's `think:false` and
qwen3's `/no_think` switch) **restored full recall (n=1 → 6) and ran 6× faster
(358 s → 61 s)**, at 0.45 similarity — the best of the models tested.

**Key finding — bigger ≠ better by default; recall and format-compliance dominate.**
Out of the box the 8B `llama3` beat both larger models on *coverage* (n=6 vs 1 and 0).
`gemma4:12b` returned **empty renames for every class (n=0)** — it produced no usable
identifier map under the JSON-schema constraint (diagnosis pending; likely the same
class of format-compliance issue). Only after disabling thinking did the 14B model
pull ahead of the 8B. Recompilability stayed 1.0 for every model, because the AST
re-assembler guarantees it regardless of how many names the model proposes.

**Practical recommendation.** Use an **instruct** model, or a reasoning model **with
thinking disabled**, for this structured-extraction task. `qwen3:14b --no-think` is the
current best local configuration; `llama3:8b` is the best speed/quality trade-off.

## Experiment 3 — B0–B3 ablation (llama3:8b)

The proposal's core evaluation: does AST slicing (B2) and SDK-anchor injection (B3)
improve recovery over a naive prompt (B1)? Run with `tools/run_ablation.py`.

| Setup | Context | Renames | Scored (n) | Semantic sim | Recompilability |
|---|---|---|---|---|---|
| B0 | Raw JADX (no renaming) | 0 | 0 | 0.00 | 1.0 (3/3) |
| B1 | Naive LLM (class only) | 8 | 6 | 0.44 | 1.0 (3/3) |
| **B2** | **+ AST slicing (call sites)** | 8 | 6 | **0.53** | 1.0 (3/3) |
| B3 | + SDK anchors (full) | 8 | 6 | 0.534 | 1.0 (3/3) |

**Finding — AST-guided context injection helps.** AST slicing (B2) lifts semantic
similarity **+0.09 over the naive prompt** (0.44 → 0.53); SDK anchors (B3) add a small
further gain (+0.004). This supports the project's core claim.

The gain comes from **caller call-site injection**: the slicer surfaces the source lines
where other classes use the target — e.g. for the anchor-poor data holder `UserSession`
(obf `c`), `new c("alice", "s3cr3t-token")` and the fact its value flows into the crypto
and HTTP classes. A naive per-class prompt (B1) cannot see this; it is exactly the
cross-class signal the thesis predicts matters.

> **Note on the earlier null result.** A first ablation run showed B1≈B2≈B3 — because a
> bug made the call graph miss **obfuscated (lowercase) class names** (`new c(...)`,
> `import a.c;` were not recognised), so B2's slicing added nothing. After fixing the
> call graph and adding caller-call-site injection, the expected B2 gain appears. Logged
> for transparency.

**Caveat.** This is still one small sample; the effect size should be re-measured on the
larger dataset. SDK anchors show little gain *here* only because these classes already
contain their own anchors in-body — their value should grow on anchor-poor classes in
real code.

## Qualitative examples (llama3:8b, AST pipeline)

| Obfuscated | Predicted | Ground truth | Note |
|---|---|---|---|
| class `a.a` | `SignatureGenerator` / `SHA256Hasher` | `CryptoUtil` | strong (crypto anchors) |
| `a.a#b()` | `generateHmac` / `hmacSha256` | `sign` | strong |
| class `a.b` | `ApiTokenRequester` | `NetworkManager` | strong (HTTP anchors) |
| `a.b#a()` | `buildJsonRequest` | `buildBody` | strong |
| `a.b#c()` | `setConnectTimeout` | `setTimeout` | strong |
| class `a.c` | `AppConfig` | `UserSession` | weak (few anchors) |
| `a.c#a()` | `getApplicationLabel` | `getToken` | weak |

**Observation.** Quality tracks **anchor richness**: classes that call distinctive
framework APIs (HTTP, HMAC/SHA-256) are recovered well; the anchor-poor data holder
(`UserSession`) is where the model guesses. This supports the project's core thesis
that SDK anchors carry the signal — and suggests the biggest quality gains will come
from (a) stronger models on anchor-poor classes and (b) richer call-graph context.

## Reproduction

```bash
python tools/build_dataset.py --src samples/app_src --rules samples/r8-rules.pro --out out/ds
python -m dex_deob run out/ds/classes.dex --out out/run --model <MODEL>
python -m dex_deob eval --out out/run --mapping out/ds/mapping.txt
```

## Raw data (CSV)

```
experiment,model,reassembler,recompilability,semantic_similarity,n_scored,naming_time_s
1,llama3:8b,flat,1.0,0.43,6,
1,llama3:8b,ast,1.0,0.42,6,
2,llama3:8b,ast,1.0,0.42,6,
2,qwen3:14b,ast,1.0,0.51,1,358
2,qwen3:14b-nothink,ast,1.0,0.45,6,61
2,gemma4:12b,ast,1.0,0.0,0,371
3,llama3:8b,B0-raw,1.0,0.0,0,
3,llama3:8b,B1-naive,1.0,0.44,6,
3,llama3:8b,B2-slicing,1.0,0.53,6,
3,llama3:8b,B3-anchors,1.0,0.534,6,
```

(Experiment 3 reuses the `reassembler` column for the ablation setup label.)
