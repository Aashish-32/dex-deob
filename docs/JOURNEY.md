# Project journey — roadblocks, fixes, and lessons

A chronological record of how the tool went from proposal deck to a working
pipeline evaluated on a real app: what broke, why, what changed, and what each
episode taught us. Commit hashes point at the change in git history
(`git show <hash>`). Current results live in [RESULTS.md](RESULTS.md); this file
is the story behind them.

**Dates:** 6–7 October 2026. **Repo:** github.com/Aashish-32/dex-deob (private).

---

## At a glance

| # | Phase | Main roadblock | Resolution |
|---|---|---|---|
| 1 | Scaffold + toolchain | JADX package was GUI-only; no JDK | Installed JDK 21, JADX CLI from GitHub, Android SDK |
| 2 | First end-to-end run | CLI flag order; renamed class broke `javac` | Parent-parser CLI; rename the file with its public class |
| 3 | Scope-correct renaming | One global name map: unrelated `a` fields collided | Private members scoped per class |
| 4 | First R8-obfuscated DEX | Rules file overwrote the hand-written ground truth | Mapping written via `--pg-map-output` only |
| 5 | AST binding pass | Class `b`, field `b`, method `b()` share one name | javalang AST resolves each token's role |
| 6 | Model comparison | qwen3 collapsed; gemma4 returned nothing | `--no-think` restored qwen3 (n 1→6, 6× faster) |
| 7 | B0–B3 ablation | Slicing had zero effect | Call graph ignored lowercase (obfuscated) class names |
| 8 | 2-app corpus | The "+0.09 thesis proven" result didn't replicate | Run-to-run variance; claim corrected |
| 9 | Real app (Unity, vLLM paths) | Prebuilt APKs have no ground truth | Build open-source source with R8 ourselves |
| 10 | Real app at scale | 3,810 files; an 11.5 MB file hung the regexes | Cheap ranking, size guard, `--max-classes` |
| 11 | Real app ground truth | App's real names never obfuscated; JADX renames; leaks | Obfuscate compiled classes under our rules; leak stripping |
| 12 | Unity GPU | Container couldn't see `/work`; port ignored | `-B /work`, `APPTAINERENV_*` |
| 13 | Scoring audit | Parser read 547 of 4,469 mapping lines; methods unscored | Robust parser, per-identifier scoring, synthetic names excluded |

---

## 1. Scaffold and toolchain

**Goal.** Turn the proposal deck (SK²Decompile's Skeleton → Skin, adapted to Android
DEX) into a Python CLI: JADX → AST context slicing → LLM naming → re-assembly →
`javac` + similarity validation.

**What we built** (`30fef70`): the `dex_deob` package with one module per pipeline
stage, a `run` / `slice` / `eval` CLI, an offline `echo` LLM backend so everything
runs without a model, and 8 unit tests.

**Roadblocks**
- Only Ollama was installed; no JDK, no JADX.
- `winget install Skylot.jadx` installed the **GUI** build only — no `jadx.bat` CLI.
  Fix: downloaded the CLI release zip from GitHub, added `bin` to PATH.
- Recent Android command-line tools need JDK 17+, but the `java` on PATH was the
  Zulu 11 JRE pulled in as JADX's dependency. Fix: point `JAVA_HOME` at OpenJDK 21
  for `sdkmanager`.
- A `qwen2.5-coder:7b` download was stopped at the user's request (4.47 GB of
  partial blobs cleaned up); `llama3:8b` chosen as the default from models already
  installed.

**Lesson.** Package managers don't always ship what the docs imply; verify the
binary you actually need exists.

## 2. First end-to-end run

Compiled a 1-class sample to a `.jar`, ran JADX → llama3 → re-assembly → `javac`.
Recovered `a→ApiClient`, `b→getHttpResponse`, `c→apiKey`, `d→baseUrl` (truth:
`NetworkManager`, `sendAuthRequest`, `authToken`, `endpoint`) — semantically close,
which is why the metric is embedding similarity rather than exact match.

**Roadblocks and fixes** (in `30fef70` follow-ups):
- `run app.jar --out X` failed: `--out` was a top-level flag that had to come
  *before* the subcommand. Fix: shared options on a parent parser so they work in
  either position.
- Recompilability was 0.0: renaming `public class a` → `ApiClient` left the file
  named `a.java`, which `javac` rejects. Fix: rename the file with its public class.
- Only 3 of 4 identifiers were scored: class ground truth was looked up by simple
  name instead of FQN. Fix: resolve classes by fully-qualified name.

## 3. Scope-correct renaming (first pass) — `d437663`

**Roadblock.** The re-assembler applied one global old→new map, so two unrelated
private `a` fields in different classes were forced to the same new name.

**Fix.** Private members keyed by owning class; classes and public members stay
global (their call sites in other files must change together).

**Limit found.** A flat name map cannot tell a class token from a member token with
the same name — handled properly in §5.

## 4. First genuinely R8-obfuscated DEX — `e4ef415`, `b6ed0aa`

Installed the Android SDK (android.jar, R8 in build-tools). Built
`tools/build_dataset.py`: `.java → javac → jar → R8 → classes.dex + mapping.txt`,
on a 4-class sample (`Main`, `UserSession`, `NetworkManager`, `CryptoUtil`).

**Roadblock.** The rules file's `-printmapping mapping.txt` was resolved by R8
relative to the *rules file's* folder and silently overwrote the hand-written
ground truth for another sample. Fix: write the mapping only via `--pg-map-output`.

**Findings from the real-DEX run.** The regex field extractor treated method-body
locals (`Mac mac`, `Throwable th`) as fields → false-positive renames. And R8 names
a class and its own members with the same letters, which the §3 guard handled by
skipping legitimate renames.

## 5. AST binding pass — `4ff507d`

**Roadblock.** Real R8 output had a class `b`, a field `b`, and a method `b()` in one
file. A name map cannot rename them differently.

**Fix.** `reassembly/ast_renamer.py`: walk the javalang AST, "claim" the exact token
behind every declaration, member access and local (located via the token stream,
because AST reference nodes lack precise positions), resolve receiver types
(`c cVar = new c(...)` ⇒ `cVar.a()` belongs to class `c`), fix imports, then
class-rename only the remaining type references. Identifier extraction moved from
regex to AST nodes too.

**Bugs found while doing it**
- A field the model didn't rename was class-renamed by the leftover pass → `this.b`
  no longer matched its declaration. Fix: claim every member token, renamed or not.
- `import a.a;` became `import SHA256Hasher.SHA256Hasher;` — the *package* `a`
  matched the class name `a`. Fix: never touch package/import lines in that pass.

**Result.** Recompilability back to 1.0; false positives gone; cross-file call sites
updated consistently.

## 6. Model comparison — `4439346`

| Model | Outcome |
|---|---|
| llama3:8b | reliable structured output |
| qwen3:14b (thinking on) | named 1 class, empty maps for the rest — its `<think>` phase fights Ollama's constrained-JSON decoding |
| qwen3:14b `--no-think` | recall restored (1→6 identifiers), **6× faster** (358 s → 61 s) |
| gemma4:12b | returned no usable map at all (undiagnosed) |

**Lesson.** For structured extraction, bigger isn't automatically better: output
format compliance and recall dominate. Added `--think/--no-think`.

## 7. B0–B3 ablation — `ddbbda4`, `8cb1ff5`

Built `tools/run_ablation.py` (B0 raw JADX, B1 class only, B2 + AST slicing,
B3 + SDK anchors).

**Roadblock.** First run: B1 = B2 = B3. Slicing added nothing.

**Cause.** The call graph only recognised **uppercase-initial** type names
(`new Foo(...)`), but obfuscated classes are lowercase (`new c(...)`,
`import a.c;`). The graph was empty, so "slicing" sent nothing extra. Also, slicing
sent caller *signatures*, not the call-site code that carries the real signal.

**Fix.** Call graph keyed off imports and `new`/`extends`; added caller **call-site
injection** (e.g. `new c("alice", "s3cr3t-token")` tells the model `c` holds a
username and token).

## 8. Two-app corpus and an honest correction — `a586ebe`

After §7 a single run showed B2 at +0.09 over B1, and we briefly wrote it up as
"the thesis holds". A second app (`store`) and `tools/run_corpus.py` showed the
aggregate was flat — and the **same B1 config on the same input scored 0.44 in one
run and 0.78 in another**.

**Cause.** ~4–6 scored identifiers per app, and Ollama is not bit-deterministic even
at temperature 0, so one name swings the mean by 0.1–0.2.

**Change.** Claim retracted in RESULTS.md, variance caveat added. **Lesson:** never
report a delta smaller than the run-to-run noise; replicate before claiming.

## 9. Toward real apps — `e117d28`, `52578d5`

- Added an OpenAI-compatible backend (`--backend openai --api-base`, for vLLM on an
  HPC node), `eval --classpath android.jar`, and Unity + real-app guides.
- **Key insight:** a downloaded APK can't be evaluated for similarity — no developer
  publishes their `mapping.txt`. Ground truth only exists if *we* compile open-source
  **source** with R8.
- Chose Google's `android/architecture-samples` TODO app (Kotlin, Compose, Hilt).
  Needed android-35; Gradle release build with R8 succeeded in 13.6 min.

## 10. Real app at scale — `b15e0c6`, `4ad166e`, `de75f50`, `2c79258`

JADX turned the APK into **3,810 Java files**. The pipeline appeared to hang.

| Symptom | Cause | Fix |
|---|---|---|
| hours of CPU, no LLM calls | every class AST-parsed and fully sliced (O(n²) call-graph scan) just to rank | rank with a cheap count, slice only the chosen classes |
| still crawling after that | ranking still parsed every file with javalang | regex count for ranking |
| still stuck | an **11.5 MB** decompiled file (R8-merged library code) made the extraction regex backtrack catastrophically | skip files > 80 KB when indexing |
| couldn't see progress | Python buffers stdout when piped | run with `python -u` |

Added `--max-classes N`, naming the N most identifier-rich classes first.

## 11. Real app: is the ground truth real? — `fb50368`, `609b2d2`, `f245073`, `90d3641`

The first real-app score (0.45) looked like a result. Inspection showed four
problems:

1. **The meaningful names were never obfuscated.** The stock release build kept
   `TasksViewModel`, `DefaultTaskRepository` etc. (Hilt/Compose keep rules); R8 only
   renamed library code and compiler lambdas. The top-ranked "app" classes were
   actually Compose Material3 internals (`ButtonColors`), and the model guessed View
   names (`OnClickListener`) — unrelated. **Fix:** compile the app normally, then run
   R8 ourselves on only its 310 compiled classes with minimal rules
   (`build_dataset.py --classes`, `samples/r8-rules-app.pro`). All 421 app classes
   renamed (`DefaultTaskRepository → data.v`).
2. **JADX renamed things on its own** (package `y` → `p080y`, field `a` → `f1a`), so
   names no longer matched `mapping.txt`. **Fix:** `--rename-flags none`.
3. **Duplicate scoring**: eight candidate names for one identifier were scored eight
   times. **Fix:** one rename per identifier.
4. **Name leakage into the model's input:**
   - JADX restores names from Kotlin metadata by default → disabled.
   - R8 mixed-case names (`A`/`a`) overwrite each other on Windows →
     `-dontusemixedcaseclassnames`.
   - Coroutine `@DebugMetadata` and `@SourceDebugExtension` carry original class,
     method and file names; Hilt aggregation annotations and Compose trace strings
     carry full class names → stripped from what the model sees.
   - Leakage went from 35+ of 84 original class names visible to **13**. The
     remaining 13 are runtime string literals (data-class `toString()`, Hilt
     ViewModel keys, Room schema) that every production APK contains — kept and
     disclosed as a caveat.

**Real-world finding worth presenting:** R8-obfuscated Kotlin apps leak original
names through coroutine debug metadata unless developers strip it.

## 12. Unity HPC GPU — `468bd0b`, `9e674cf`, `903bdc2`

**Why.** Local Ollama falls back to **CPU** (GPU discovery fails), so naming 25 real
classes took 11 minutes.

**Setup.** Official Ollama container via Apptainer on a Unity GPU node, SSH tunnel
to `localhost:11435`, pipeline unchanged (`scripts/unity_ollama_gpu.sbatch`,
[UNITY.md](UNITY.md)).

| Roadblock | Fix |
|---|---|
| Job stuck `PENDING (Priority)` | accept more GPU types (llama3:8b needs ~6 GB) |
| `mkdir /work: read-only file system` | Apptainer mounts only `$HOME`; add `-B /work` |
| per-job port ignored | the image's own `OLLAMA_HOST` wins; use `APPTAINERENV_OLLAMA_HOST` |
| long prompts silently truncated | Ollama defaults to a 4,096-token context; set `num_ctx` 8,192 |

**Result.** GTX 1080 Ti: 51 tok/s generation, ~1,730 tok/s prompt processing —
roughly 15–20× faster than the CPU on these long prompts.

## 13. Scoring audit — `925cc71`

**Symptom.** 326 renames proposed, only 69 scored.

**Cause.** The `mapping.txt` parser read **547 of 4,469** member lines. It missed
line-numbered methods (`0:3:void f():6:6 -> a` — nearly every method line R8
writes) and Kotlin names with `-`, and misread inline frames. So **almost no method
renames were ever scored, in any run up to this point**. Separately, scoring was
keyed by predicted name, so two identifiers predicted as `getTask` counted once.

**Fix.** Robust member parser (fields vs methods kept apart, inline frames skipped),
one `(predicted, truth)` pair per identifier, compiler-generated truths (`$stable`,
`copy$default`) excluded and reported separately, exact-match rate added.

**Impact.** Every similarity value recorded before this commit (§2–§8) needs
re-scoring; recompilability and qualitative findings are unaffected.

---

## Where things stand

**Headline real-app result** (TODO app, 25 classes, llama3:8b, full pipeline):
semantic similarity **0.689**, exact match **31.5%**, over 203 human-named
identifiers. Examples: `filterTasks` and `taskRepository` exact;
`TasksViewModel → TaskViewModel`; `LocalTask → TaskEntity`.

**In progress / next**
- B0–B3 ablation on the real app (running on the Unity GPU).
- Re-score the synthetic experiments with the fixed scorer and rewrite RESULTS.md.
- Quantify how much field exact-match comes from `toString()` string literals.
- Cancel the Unity job when done (`ssh unity "scancel -n dexdeob-ollama"`).

## Lessons for the presentation

1. **Validate the ground truth before trusting a number.** Three times a plausible
   score turned out to measure the wrong thing (unobfuscated names, misaligned
   mapping, half-parsed mapping).
2. **Leakage is subtle.** Decompilers and compilers re-insert original names through
   metadata; an evaluation must actively strip it.
3. **Small samples lie.** Run-to-run variance exceeded the effect we hoped to show;
   replicate and report spread.
4. **Bigger models aren't automatically better** for structured output; disabling
   reasoning mode mattered more than parameter count.
5. **Real code breaks assumptions** that toy samples never test: lowercase class
   names, 11 MB files, mixed-case collisions, Kotlin synthetics.
