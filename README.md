# DEX De-obfuscation — Two-Phase LLM Pipeline

Recover meaningful identifier names from **R8/ProGuard-obfuscated Android apps** by
adapting SK²Decompile's *Skeleton → Skin* methodology from native binaries to
**Android DEX bytecode → Java**.

```
Obfuscated APK/JAR (R8/ProGuard)
   │
   ▼  Phase 1 · SKELETON
JADX decompile  ──►  valid Java with placeholder names (a, b, c)
   │
   ▼  CONTEXT ENGINE
AST & call-graph slicer (javalang/tree-sitter) + SDK anchor injection
   │
   ▼  Phase 2 · SKIN
LLM (Ollama / API)  ──►  JSON identifier map  { old → new, confidence }
   │
   ▼  RE-ASSEMBLY
apply renames via AST
   │
   ▼
De-obfuscated, readable Java  ──►  VALIDATION (javac + metrics)
```

The key contribution is **AST-guided context injection**: instead of dumping a whole
codebase into the prompt, each class is sliced to its own AST plus the signatures of
its immediate callers/callees, and anchored with framework references R8 cannot rename
(`android.security.keystore`, `java.net.HttpURLConnection`, …). The LLM is constrained
to a strict JSON schema.

## Status and results

Complete and evaluated on **every class of 10 real open-source Android apps** (5 Java,
1 mixed, 4 Kotlin; 4,197 classes, 17,056 developer-written names), each obfuscated with R8 and
scored against its `mapping.txt`, using `qwen2.5-coder:32b`:

| | Semantic similarity | Exact match | Still compiles after renaming (with safety net) |
|---|---|---|---|
| Java apps | 0.59–0.73 | 5–17% | 84–100% (86–100%) |
| Mixed app | 0.72 | 19% | 87% (90%) |
| Kotlin apps | 0.72–0.80 | 23–42% | 81–96% (81–98%) |

Those numbers are for `qwen2.5-coder:32b`. The newer **`qwen3.6:27b` (now the
default)** gets **+7.6 points** more names exactly right on the same names (27.8% exact
on average), with no loss in recompilation, and its confidence scores are meaningful
enough to filter on. On my own app, written after that model's release, it gets 51% of
names exactly right, so the results aren't explained by memorization.
AST slicing helps clearly on one app (+11 pts exact match) but not consistently, and
SDK anchors show no consistent benefit. Full results: [docs/RESULTS.md](docs/RESULTS.md).
Paper-style write-up: [paper/dex-deob-paper.pdf](paper/dex-deob-paper.pdf).
How we got there: [docs/JOURNEY.md](docs/JOURNEY.md). Raw data: [results/](results/). Implementation state:
[docs/STATUS.md](docs/STATUS.md).

## Project layout

```
dex_deob/                 Python package — the pipeline
  cli.py                  Command-line entry point
  config.py               Run configuration
  pipeline.py             Orchestrates the stages end to end
  phase1_skeleton/        JADX wrapper (DEX/APK → Java)
  context/                AST slicer, call graph, SDK anchors
  phase2_skin/            LLM client, prompt builder, output schema
  reassembly/             Applies the rename map back onto the source
  validation/             javac compile check + evaluation metrics
  datasets/               R8 mapping.txt parser (ground truth)
samples/                  Small hand-made inputs for a vertical slice
tests/                    Unit tests
tools/                    Dataset building, ablation runs, offline scoring, report tables
scripts/                  Final-eval and Unity HPC launch scripts
docs/                     Results, journey, setup and design notes
```

## Requirements

- **Python 3.10+** (developed against 3.14)
- **JADX** (CLI) — Phase 1 decompiler · https://github.com/skylot/jadx
- **JDK 17+** (`javac`) — validation/recompile step
- **Ollama** (optional, for local inference) · https://ollama.com — default model `qwen3.6:27b` (needs a ~24 GB+ GPU; small local alternative: `llama3:8b`) (any code-capable model works; set with `--model`)

Python deps:

```bash
python -m pip install -r requirements.txt
```

External tools are discovered on `PATH`, or pointed to explicitly via config /
environment variables (`JADX_BIN`, `JAVAC_BIN`, `OLLAMA_HOST`, `OPENAI_BASE_URL`). See
[docs/SETUP.md](docs/SETUP.md).

**LLM backends:** `--backend ollama` (local, default), `--backend openai`
(`--api-base` → any OpenAI-compatible server, e.g. vLLM on an HPC node — see
[docs/UNITY.md](docs/UNITY.md)), or `--backend echo` (offline stub). Disable a
reasoning model's thinking with `--no-think`.

## Quick start

```bash
# 1. De-obfuscate an APK/JAR/DEX end to end (default model: qwen3.6:27b, 32k context)
python -m dex_deob run path/to/app.apk --out ./out

#    ...with the compiler safety net (needs the app's libraries on the classpath)
python -m dex_deob run app.apk --out ./out --classpath "path/to/android.jar" --verify-compile

#    ...with a small local model instead (much weaker; see docs/RESULTS.md §6)
python -m dex_deob run app.apk --out ./out --model llama3:8b --num-ctx 8192

# 2. Run only the context slicer on already-decompiled Java (no external tools)
python -m dex_deob slice ./samples/obfuscated --class a

# 3. Evaluate against R8 ground truth (only if you have the build's mapping.txt)
python -m dex_deob eval ./out --mapping mapping.txt
```

**What you get.** `out/skin/` is the app's decompiled Java with the obfuscated
class, method and field names (`a`, `b`, `c.d`) replaced by recovered names, renamed
consistently across files. `out/work/renames.json` is the rename map. The program
logic comes from JADX: equivalent Java, not the author's original text. Comments,
formatting and parameter/local-variable names aren't recoverable, and Kotlin apps
come back as Java.

**Long runs.** The model names one class at a time: about 30–45 s per large class
with a 27–32B model on a GPU (measured in the evaluation; ~5–10 s on average over all
classes), so a whole app can take
hours, and far longer on a CPU. Use `--max-classes N` to name only the N
classes with the most obfuscated identifiers. Progress is printed per class with a
time estimate and saved as it goes. If a run is interrupted, rerun the same command
and it resumes where it stopped; `--fresh` starts over. The model is checked before
anything starts, so a missing model fails in seconds, not after decompiling.

## Evaluation

Two metrics, mirroring SK²Decompile's two phase rewards:

| Metric | What it measures | How |
|---|---|---|
| **Skin quality** | identifier semantic similarity | `cos(embed(predicted), embed(original))` |
| **Skeleton integrity** | re-compilability rate | % of files that still pass `javac` after renaming |

Baselines / context ablation:

| | Setup |
|---|---|
| **B0** | Raw JADX (no renaming) |
| **B1** | Naïve LLM (the class alone) |
| **B2** | AST slicing (class + call graph) |
| **B3** | + SDK anchors (full pipeline) |

## References

See the project proposal deck and `docs/REFERENCES.md`.
