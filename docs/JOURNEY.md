# Project journey — roadblocks, fixes, and lessons

A chronological record of how the tool went from proposal deck to a working
pipeline evaluated on five real apps: what broke, why, what changed, and what each
episode taught us. Commit hashes point at the change in git history
(`git show <hash>`). Current results live in [RESULTS.md](RESULTS.md); this file
is the story behind them.

**Dates:** 6–13 October 2026. **Repo:** github.com/Aashish-32/dex-deob (private).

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
| 14 | Parser choice | javalang rejected 24/310 real files (Kotlin-mangled names) | tree-sitter for extraction: 100% vs 96.3% precision |
| 15 | Context window + bigger GPU | 1 in 5 real classes overflowed llama3's 8k window | llama3.1:8b @ 24k on a URI L40S: +0.066 similarity |
| 16 | Real recompilability | Recompile check ran with no libraries (10/310 compiled) | App's 83 library jars on the classpath (SK²Decompile's "headers") |
| 17 | Renamer on real code | Class renames keyed by simple name; `a` exists in every package | Fully-qualified resolution, collision guard, compiler safety net |
| 18 | Compile-check audit | javac silently stopped type-checking; numbers inflated | Two-pass compile; planted-error probe test |
| 19 | More apps + code freeze | javac itself crashed on 4 Aegis files; type-check incomplete | End-of-input sentinel + chunked/bisecting fallback; tag `eval-v3` |
| 20 | Final runs on Unity | GPU idle while javac ran; cold-start timeouts; Wi-Fi blocked SSH; tunnel drop crashed 3 apps | Recompile offline; lock file; warm-up; saved renames made the crash lossless |
| 21 | Offline recovery | Local embeddings 2 s/call → hours | Embedding job on a GPU + deduped concurrent embedding: 50 s/app |
| 22 | Renamer on 5 apps | Enum constants, static members, `this.a.p` chains broke compiles | Role-aware enum/static handling; field-type chains (Catima 86→90%) |
| 23 | Reading the results | Identical repeats hid sampling uncertainty; confounded language claim | Paired bootstrap CIs; naming-convention and leakage splits |
| 24 | Every class, 10 apps | Recompilation fell to 43–70%: cross-class renames inconsistent | Seven re-assembler fixes (overrides, inheritance, scoping, visibility): 81–100% |
| 25 | Taskbar outlier | One name was the keyword `default`; ~40 files failed | Reject Java reserved words: 65% → 89% |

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

## 14. Parser choice: tree-sitter for extraction — `fb63fb8`

**Roadblock.** javalang (strict, Java 8) failed on 24 of 310 real decompiled files, and
those fell back to regex. Cause: with renaming disabled, JADX keeps Kotlin's *mangled*
names (`TextKt.Text--4IGK_g`), which aren't legal Java.

**Fix.** tree-sitter is error-tolerant: the bad span becomes an `ERROR` node and the
rest of the file still parses. A/B on the real app: members extracted that really exist
in R8's mapping — tree-sitter **1,035/1,035 (100%)** vs javalang+regex **1,031/1,071
(96.3%, 40 false positives)**, and faster. Tree-sitter became the default for
extraction; the renamer stayed on javalang (see §17 — it didn't need replacing).

## 15. Context window and a bigger GPU — `903bdc2`, `d4d0db3`

**Finding.** Ollama's default 4,096-token context, then llama3's own 8,192-token limit,
silently cut the *start* of long prompts — the class source. 5 of the 25 largest real
classes (up to ~20k tokens) overflowed in every setup.

**Change.** Long-context model `llama3.1:8b` (128k) with a 24k window, on a 48 GB
**L40S**. Unity's shared `gpu` queue left the job pending; the URI-only **`uri-gpu`**
partition started it immediately.

| Model | Window | Similarity | Exact match |
|---|---|---|---|
| llama3:8b | 8k | 0.683 | 29.2% |
| llama3.1:8b | 24k | **0.749** | **38.2%** |

(Single B3 pilots, same 25 classes, `eval-v1`. Final numbers use repeats.)

**Lesson.** A context window is a hard model property, not a cost setting; overflow is
silent and drops exactly the code you most need.

## 16. Recompilability with the app's libraries — `4d42f48`

**Roadblock.** Each decompiled file was compiled alone with no classpath, so only 10 of
310 compiled and "recompilability 1.0" meant nothing.

**Fix.** Like SK²Decompile, which *"provide[s] the compiler with the header of the
ground-truth IR"*, give javac the context: `android.jar` + the app's **83 library jars**
(resolved by `tools/print_classpath.gradle`, AARs unpacked to `classes.jar`), and compile
the whole tree in one run so files see their sibling classes.

## 17. The renamer on real code — `4d42f48`

With a meaningful compile check, renaming broke files. `tools/compile_diff.py` showed why:

1. **Class renames keyed by simple name.** R8 reuses `a`, `b`, `c` in *every* package;
   renaming one `a` renamed all of them — an unrelated annotation became `TaskEntity`,
   two classes both became `ComposeHelper` and one file overwrote the other.
   **Fix:** key by fully-qualified name; resolve each simple name per file through its
   package and imports, as javac does.
2. **Fully-qualified references** (`com.example…todoapp.a.d`) weren't rewritten.
3. **Name collisions** — two classes in a package, or two members in a class, given the
   same name. **Fix:** keep the higher-confidence rename, drop the other.
4. **Clash with an inherited method** (`private void getApplication()` vs Android's
   `Activity.getApplication()`). **Fix:** a compiler safety net — compile after renaming
   and roll back the renames of any class whose file regressed (`--verify-compile`).

## 18. Auditing the compile check itself — `685b3d5`

**Symptom.** After §16–17 the numbers looked perfect: 162/310 compiled before renaming,
162/162 after. Too good to trust, so we **planted deliberate type errors** in "compiling"
files at the start, middle and end of the list. Only the first was detected.

**Cause.** Some decompiled files have *syntax* errors (the mangled names). Forcing javac
to keep type-checking past errors made it abort internally on those (exit status 4), and
every file it hadn't reached counted as "compiling". Without the flag it stops after
parsing and type-checks nothing.

**Fix.** Two passes: find syntax-error files first (they count as failing), then
type-check the rest. Abort is now an error, not a silent pass. Probe test: 4/4 planted
errors detected, nothing else changes.

**Corrected real-app recompilability** (same 326 renames, 83 libraries on the classpath):

| Re-assembler | Still compiling | Rate |
|---|---|---|
| Original (simple-name keys) | 42 / 59 | 71.2% |
| Fixed (FQN keys, collision guard) | 58 / 59 | **98.3%** |
| Fixed + compiler safety net | 59 / 59 | **100%** (9 of 326 renames rolled back) |

The honest baseline is **59 of 310** decompiled files compiling at all; the other 251
fail before any renaming (decompiled Kotlin isn't always valid Java), which is exactly
why the metric counts only files that compiled before.

**Lesson.** Validate the measuring instrument, not just the system: a plausible
perfect score was an artifact of the compiler giving up silently.

**Code freeze.** `eval-v1` (naming path) and `eval-v2` (everything) are git tags; all
final results come from `eval-v2`.

---

## 19. More apps, and a compiler that crashed — `e12d4e8`, `f2e3b7e`, `289ccad`

**Goal.** One TODO app can't support claims about real-world effectiveness, so the
corpus grew to five apps: Markor and Aegis (Java), Catima (mixed), Fossify Notes and
TODO (Kotlin). `tools/prepare_real_app.py` turns a cloned app into a dataset (build,
obfuscate only the app's classes, resolve the Gradle classpath, generate `R.jar`).

**Roadblock.** On Aegis, javac **crashed** (an internal exception, not a compile error)
on 4 files. After the §18 audit we knew a silent stop inflates the numbers, so
"javac exited" could no longer be trusted to mean "javac checked everything".

**Fix.** A sentinel file with a deliberate error is compiled *last*. If javac doesn't
report it, the type-check was incomplete, and the compile is redone in chunks,
bisecting down to the crashing files, which count as failing. Then the code was frozen
as tag **`eval-v3`** before the final runs, so later fixes couldn't silently change
the ablation.

## 20. Running the final evaluation on Unity — `9c990a3` … `8d2ecdd`

Five apps × B0–B3 × 3 repeats with `qwen2.5-coder:32b` at 32k context, on Unity GPUs
(one job per app group, launched as each GPU came up).

| Problem | Effect | Fix |
|---|---|---|
| Each run also compiled the app (~4 min on Aegis, longer with the crash fallback) | GPU sat idle during javac; the timeline overran | `-NoRecompile`: runs save their renames, and recompilability is computed offline later (`tools/recompile_from_renames.py`, checked to give identical numbers) |
| Two GPU jobs could pick up the same app | Overwritten results | `.running.lock` per app |
| The first request in a job timed out while the 32B model loaded | One class missing from repeat 1 | Warm-up request, 600 s timeout; repeats missing a class that other repeats have are excluded and marked |
| Café Wi-Fi blocks SSH port 22 (also when a phone hotspot relays the same Wi-Fi) | Couldn't reach Unity | Run from a different network |
| SSH tunnel dropped near the end | Markor, Aegis, TODO crashed in the final scoring step, before writing `ablation.json` | Nothing lost: every run had already saved `renames_*.json` (see §21) |

## 21. Recovering offline — `7532508`, `6b638e9`

The crashed apps still had every proposed rename on disk, so the scores could be
recomputed. `tools/score_from_renames.py` re-scores any run from its saved renames
and `mapping.txt`.

**Roadblock.** Similarity needs `nomic-embed-text`. Locally (no usable GPU) that's
**~2 s per embedding**. With thousands of names, re-scoring would take hours, and the
CPU was also needed for javac.

**Fix.** A small Unity GPU job serving only the embedding model, plus a scorer that
collects every unique name across an app's runs and embeds each once, 16 requests in
parallel (the work is network-bound over the tunnel). **50 seconds per app.** The
recomputed numbers match the in-run ones exactly (same embedding model). Recompilation
ran locally in parallel.

**Finding: determinism.** At temperature 0 on the GPU, the three repeats of every
setup were **identical**. The large run-to-run variance in §8 came from scoring ~5
identifiers on a CPU backend, not from the method.

## 22. The renamer on five apps — `0c73ef4`, `9a29d21`

New apps exposed new re-assembly bugs (each only changes how renames are written back,
not which names are proposed):

- **Enum constants** whose names matched a same-package class were renamed as that
  class. Now claimed as members of their enum.
- **Static members via a class path** (`Foo.bar`, `a.b.c.d`) weren't renamed. Now
  resolved through the qualifier's class.
- **Field chains** (`this.a.p` in a listener reaching its activity's field) stopped
  after the first hop. The renamer now knows each field's declared type and follows
  the chain.

Raw recompilability: Catima 86.0% → **89.7%**, Markor 97.8% → **98.9%**. The rest
(e.g. `c.d` when `c` is both a package and a class) is left to the compiler safety net.

## 23. Reading the results honestly — `fa5a249`

Three traps, caught while writing up:

1. **Identical repeats ≠ certainty.** "± 0.000" only says the model is deterministic.
   The real uncertainty is which identifiers were sampled, so each ablation step is
   now a paired difference over identifiers with a bootstrap 95% CI. That leaves
   AST slicing significant on Fossify (+10 pts) and TODO (+2 pts), and SDK anchors
   inconsistent.
2. **Naming conventions.** Aegis fields are `_context`-style, so a correct `context`
   scored as a miss. A convention-free exact match lifts Aegis from 21% to 33%.
3. **A confounded comparison.** R8 records each class's source file, so we split
   exact match by `.java`/`.kt` inside each app, and at first read it as "Kotlin wins
   even inside the same app". But the `.java` classes in the Kotlin apps are generated
   code (Hilt, Room, ViewBinding), two per app. The only fair case, Catima, shows a
   small gap (17.6% vs 20.4%). Separately, names visible in string literals
   (`toString()`) are recovered 1.5–4× more often, but the Kotlin apps stay ahead even
   without them. So the Java/Kotlin gap is mostly about the apps, not the language.

**Code freeze.** `eval-v3` produced the names; `eval-v4` (re-assembler fixes + offline
tooling) produced the recompilability numbers.

---

## 24. Naming every class of 10 apps — `name_all.py`, `7e6c344`, `25af4ea`

**Goal.** The ablation named each app's 25 largest classes: 29–52% of the obfuscated
names. To say how the tool does on a *whole* app, name every class. And to
strengthen the Java/Kotlin comparison, add more apps.

**More apps.** Seven candidates were picked by their real language mix on GitHub,
single-module and from different authors. Five built:

| App | Problem | Fix |
|---|---|---|
| LibreTorrent | R8 crashed: the build tools' R8 (API 36) was given the API 37 platform | Use the newest platform R8 supports (`ff030eb`); still crashes on this app, dropped |
| Simple Keyboard | Repo is missing the Gradle wrapper jar | Copy one in (it's generic) |
| Simple Keyboard | `R.jar` not found: newest Android Gradle plugin uses a new folder | Added that folder (`compile_and_runtime_r_class_jar`) |
| Omni-Notes, NetGuard | Their own Gradle builds fail | Dropped |
| Taskbar | GitHub says 20% Kotlin, but the app module is all Java | Grouped as Java |

Result: Termux, Simple Keyboard, Taskbar (Java), Notally, Material Files (Kotlin).

**Running it.** `tools/name_all.py` names every class, largest first, and appends each
result to `progress.jsonl` the moment it finishes, so a killed job resumes.
`scripts/unity_name_all.sbatch` runs the model server *and* the naming in one GPU job,
so nothing depends on an SSH tunnel or the laptop. Up to six GPUs ran at once, one
app each; a per-app lock (refreshed after every class) stops two jobs from naming the
same app. About 10 s per class on an L40S; all 4,197 classes in a few hours.

**Naming results** held up: similarity 0.59–0.80, exact 5–42%, and every Kotlin app
beats every Java app on exact match. The 25-class sample was representative for three
of five apps, a little optimistic for Aegis, and clearly optimistic for TODO, whose
largest classes leak their names through `toString()`.

**Roadblock: recompilation collapsed.** With every class renamed, only 43–70% of
previously compiling files still compiled (vs 90–100% on the 25-class sample). Naming
every class exercises cross-class references the sample barely touched:

| Bug | Example | Fix |
|---|---|---|
| Bare names always treated as locals | `if (c == null) c = new b(ctx)`: the static field's declaration was renamed, its uses weren't | Java's rule: local or parameter if one is declared in the enclosing method or lambda, else a field |
| Variable named like its type | `private final a a;`: the claim took the type token, so the name was class-renamed | Claim the type token first |
| Synthetic class comment | `public final /* synthetic */ class X`: file not renamed with its class | Allow comments in the pattern |
| Overrides named separately | Interface method `formatText`, implementation `a`: no longer overrides | One name per override group (most confident); dropped if it collides anywhere |
| Inherited members | `super.n()`, inherited `m()`: not renamed | Look members up through app superclasses/interfaces |
| Private vs inherited | R8 reuses a private field's letter for an accessible superclass field | Skip other classes' private members, as Java does |
| Qualified member named like its qualifier | `a.a(x)`: the method token was read as the class path `a.a` | Match the member token by its exact qualifier chain |

| Raw recompilability | Termux | Markor | Catima | Aegis | Fossify |
|---|---|---|---|---|---|
| First full-app run | 43% | 67% | 68% | 70% | 70% |
| After all fixes | **100%** | **92%** | **87%** | **84%** | **81%** |

All ten apps: 81–100% raw after §25's fix, 81–100% with the safety net. 28 tests,
one per bug class.

**Should we switch the re-assembler to tree-sitter?** None of these bugs were parser
bugs: they were name-resolution rules, and tree-sitter would need the same ones.
javalang fails on 1.1% of files (47 of 4,212), mostly decompiled Kotlin that doesn't
compile anyway. Not worth a rewrite of the most-tested component.

**Lesson.** A sample that's convenient for measuring the model can hide bugs in the
code around it. The 25 largest classes rarely referenced each other's renamed
members; whole apps do constantly.

**Code freeze.** `eval-v5`: the full-app numbers (RESULTS.md §0).

## 25. One keyword sank an app — Taskbar

**Symptom.** After §24, Taskbar was the outlier: only 65% of files still compiled after
renaming, while a quick diagnostic run claimed 88%.

**Cause.** The model named one constant `default`, a Java keyword. That's a syntax
error in `TaskbarUtils`, the app's central 1,300-line utility class. The compile check
correctly sets aside files with syntax errors, so every file that uses
`TaskbarUtils` (most of the app) failed with "cannot find symbol". One bad name out
of 1,104 failed ~40 files. The diagnostic's 88% was the §18 trap again: it has no
syntax pass, so javac never type-checked the files after the error.

**Fix.** Names are checked against Java's reserved words and literals when the
model's output is parsed, and again in the renamer (which also covers renames saved
before the check existed). Contextual keywords like `record` stay legal for fields and
methods, and are rejected only as class names. Taskbar: **65% → 89%** raw; the
safety net now rolls back 115 renames instead of 315. It was the only keyword in
18,074 names.

**Code freeze.** `eval-v6`: full-app recompilation numbers.

---

## 26. A newer model, and the libraries that vanished — `fab9fc5`, `b458a2c`, `a9c9831`

**Question.** Is `qwen2.5-coder:32b` still the right model? Qwen3.6 (April 2026) and
Qwen3-Coder had come out since the pilot (RESULTS.md §6). We re-ran the full-app
evaluation, every class of all 10 apps, with `qwen3.6:27b` and `qwen3-coder:30b`.

**Getting the models onto Unity.** Three things broke before any naming happened:
- Unity had reorganised its GPU partitions: the old `gpu` partition no longer has
  L40S/A100 cards, so jobs asking for them sat at `BadConstraints`. Jobs now use
  `uri-gpu`, `gpu-highvram` and `gpu-preempt-highvram`.
- Model downloads failed on every node: Ollama's downloader only tried IPv6, which
  Unity can't route. `scripts/unity_fetch_models.sh` fetches the model files over IPv4
  with `curl -4` and checks each file's SHA-256.
- Qwen3.x models are "thinking" models; as in the earlier pilot, their reasoning phase
  must be off for constrained-JSON output. This is now automatic for qwen3.x.

**Comparing fairly.** The scorer now saves every name's score
(`per_name_B2_r1.json`), so models are compared **name by name** on exactly the
identifiers both named, with bootstrap CIs (`tools/compare_models.py`), plus a strict
score in which a skipped name counts as wrong, so no model looks better by naming less.

**The libraries had vanished.** Recompiling needs each app's ~70–150 library jars. They
lived only in Gradle's cache, which deletes jars unused for ~30 days, and the first five
apps' build folders had been in `%TEMP%`, which had been cleared. Even the apps built a
month ago had lost most jars (Material Files: 142 of 151). A recompile against the
remaining classpath looked plausible but measured the wrong thing (Material Files: 200
files "compiling before" instead of 918).

**Fix.** Each app was rebuilt at the commit it was first built from (recovered from the
session log; now recorded in `dexdeob_apps/APP_COMMITS.txt`). The rebuilt R8 mappings
differ, because the Android build tools updated R8 (8.10.9 → 9.2.4), but the
obfuscated datasets aren't rebuilt: only the jar list matters, and it matched exactly,
every jar name and version, for all 10 apps. All jars were then copied out of Gradle's
cache into a durable folder (`dexdeob_apps/libs`, 509 MB). Re-running the baseline's
recompilation reproduced the published numbers exactly, with one exception: Simple
Keyboard's and Material Files' safety-net values had been computed *before* the
reserved-word fix (§25), so they were slightly stale (85.5% → 86.2%, 93.6% → 94.3%).
They're corrected in RESULTS.md §0.

**Faster runs.** `qwen3.6:27b` is a dense model, slower per class than the
mixture-of-experts `qwen3-coder:30b`. Material Files alone was heading for 3+ hours on
one GPU. `name_all.py --shard i/n` splits one app across many GPU jobs (round-robin by
class size, per-shard progress files; the last shard to finish writes the result).
Material Files then finished in ~35 minutes on 10 GPUs. Jobs now ask for H100/A100
first.

**Result** (RESULTS.md §9). `qwen3.6:27b`: **+9.5 points** exact match over
`qwen2.5-coder:32b` on 18,066 paired names (CI +8.9 to +10.0), better on 9 of 10 apps,
with no loss in recompilation. Its confidence is meaningful: names it rates ≥ 0.95 are
51% exactly right, against 26% for the old model's. `qwen3-coder:30b`: +1.5 points.
`qwen3.6:27b` is now the default model.
(These numbers still counted Kotlin's compiler-generated names; §27 corrects them to
+7.6 points and +0.2 points.)

## 27. Names nobody wrote, and an app nobody had seen

**The test.** The open question from §26 was memorization: are the scores partly the
model recalling public apps? The direct check is an app the model can't have seen, so
I ran two of my own apps through the same pipeline: My Rings (first commit 2026-10-20,
six months after `qwen3.6:27b`'s release) and RootMasterApp.

**The surprise.** RootMasterApp scored 90.5% exact, far above any public app. That was
too good. 88% of its scored names were ones no developer wrote: Kotlin compiles each
lambda and coroutine into a hidden class whose members are always called `invoke`,
`invokeSuspend`, `create`, `label` and `result`, and each `object` gets an `INSTANCE`
field and each companion object a `Companion`. R8 renames them, the mapping records
the originals, and the scorer counted them. Their names are fixed by the compiler, so
a model guesses them from the bytecode shape: across the 10 apps they were only 6% of
names, but `qwen3.6:27b` got 72% of them right against 30% on developer-written names
(`qwen2.5-coder:32b`: 30% vs 23%). Part of the newer model's lead was boilerplate.

**The fix** (`validation/metrics.py`). The scorer already dropped names containing `$`;
it now also drops these, but only in context. A first, name-only rule would have thrown
out 35 real names, such as Aegis's `ChangelogDialog.create()`, Taskbar's
`AppEntry.label` and a Java singleton's `INSTANCE`. So the lambda/coroutine members are
excluded only inside a compiler-generated class (`Foo$load$1`), and
`INSTANCE`/`Companion` only in Kotlin classes, read from R8's `sourceFile` records (now
parsed by `datasets/mapping.py`). `tools/rescore_per_name.py` re-applies the rule to the
saved per-name scores without the embedding model.

**What changed.**
- 10-app mean exact match with `qwen3.6:27b`: 30.8% → **27.8%**. Gain over
  `qwen2.5-coder:32b`: +9.5 → **+7.6 points** [+7.0, +8.1], still on 9 of 10 apps.
- `qwen3-coder:30b`'s +1.5 becomes +0.2 [−0.3, +0.7]: no gain at all.
- The ablation: TODO's slicing gain (+1.9, significant) becomes +1.5 [+0.0, +3.5], so
  AST slicing is clearly significant on one app (Fossify Notes, +11), not two.
- Java apps are untouched; Kotlin apps drop a little; TODO's names fall from 700 to 445.

**The unseen app.** On My Rings' 1,004 developer-written names, `qwen3.6:27b` gets
**50.7%** exact (similarity 0.767). On names that appear in no string literal it gets
33%, close to the public Kotlin apps' 37%, so memorization wasn't what made them look
good. 86% of files still compile with the safety net. RootMasterApp has only 40
developer-written names (35% exact), too few to say much (RESULTS.md §10).

**Lesson.** Same as §1, one level down: check what the answer key contains. "Every name
in the mapping" isn't "every name a developer chose".

---

## Where things stand

**At scale** ([RESULTS.md](RESULTS.md) §0): every class of 10 real apps, 4,197 classes,
17,056 developer-written names, `qwen2.5-coder:32b`, B2:

| | Java (5 apps) | Mixed (Catima) | Kotlin (4 apps) |
|---|---|---|---|
| Semantic similarity | 0.59–0.73 (mean 0.66) | 0.72 | 0.72–0.80 (mean 0.75) |
| Exact match | 5–17% (mean 12%) | 19% | 23–42% (mean 33%) |
| Still compiles, raw / safety net | 84–100% / 86–100% | 87% / 90% | 81–96% / 81–98% |

- Ablation (25 largest classes, 5 apps): AST slicing helps significantly on 1 of 5
  apps (+11 points on Fossify Notes; TODO +1.5, borderline); SDK anchors show no
  consistent benefit.
- Kotlin apps score far higher, on every pairing. Leakage and naming conventions
  explain part of it, not all.
- **Model:** `qwen3.6:27b` beats `qwen2.5-coder:32b` by +7.6 points exact match on the
  same names (27.8% exact on average) and is now the default (RESULTS.md §9). Its
  confidence works as a filter.
- **Unseen code:** 50.7% exact on my own app, written after the model's release
  (RESULTS.md §10).

**Open items**
- Per-class rollback in the safety net is coarse; per-identifier rollback would keep
  more names.
- `c.d` package/class ambiguity in the re-assembler.
- The ablation at full scale, and with `qwen3.6:27b`.
- Memorization: tested on one app written after the model's release (§27); more
  post-release apps would make that conclusion firmer.

## Lessons for the presentation

1. **Validate the ground truth — and the instrument — before trusting a number.**
   Four times a plausible score measured the wrong thing: unobfuscated names, a
   misaligned mapping, a half-parsed mapping, and a compiler that silently stopped
   checking (caught only by planting deliberate errors).
2. **Leakage is subtle.** Decompilers and compilers re-insert original names through
   metadata; an evaluation must actively strip it.
3. **Small samples lie, and so do identical repeats.** At n≈5 the noise exceeded the
   effect; at n in the hundreds with a deterministic model, repeats agree perfectly,
   but that says nothing about sampling. Test differences over the sampled units.
4. **Bigger models aren't automatically better** for structured output; disabling
   reasoning mode mattered more than parameter count.
5. **Real code breaks assumptions** that toy samples never test: lowercase class
   names, 11 MB files, mixed-case collisions, Kotlin synthetics.
6. **Save intermediate outputs.** Because every run wrote its renames before scoring,
   a dropped tunnel cost minutes, not GPU-hours.
7. **Look for confounds before naming a cause.** "Kotlin is easier" was partly
   generated code, naming conventions and string leakage.
8. **A convenient sample can hide bugs in the code around the model.** The 25-class
   sample measured the model fine but rarely exercised cross-class renaming; whole
   apps broke it immediately.
9. **Keep everything a measurement depends on.** The renames and mappings were
   archived, but the library jars lived in a cache that expires. Recompilation became
   unreproducible within a month, and a recompile against the partial classpath gave
   plausible but wrong numbers.
10. **Newer beats "specialised".** The newer general model (`qwen3.6:27b`) beat both
    code-specialised models by a wide margin.
11. **Check what the answer key counts.** The mapping holds names the compiler
    invented; counting them inflated the newer model's lead by about two points and turned
    one borderline ablation result into a "significant" one.
