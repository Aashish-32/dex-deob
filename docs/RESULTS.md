# Results

Evaluation of the tool on **real open-source Android apps**. Each app was built from
source, its own classes were obfuscated with R8, and the R8 `mapping.txt` was kept as
ground truth. The tool de-obfuscated each app, and the recovered names were scored
against that mapping.

There are four parts:

1. **At scale (§0): every class of 10 apps**, with the best setup (B2) and
   `qwen2.5-coder:32b`. 4,197 classes, 17,056 scored names. This is the answer to
   "how well does the tool work on a real app?". Tables: [full_tables.md](full_tables.md).
2. **The ablation (§1–§8): the 25 largest classes of 5 apps**, setups B0–B3 × 3
   repeats. This answers "which parts of the context pipeline help?". Tables:
   [final_tables.md](final_tables.md).
3. **Model comparison (§9): the full-app evaluation repeated with newer models.**
   `qwen3.6:27b` is clearly better and is now the tool's default model. Full tables:
   [model_comparison.md](model_comparison.md).
4. **Code the model can't have seen (§10): two apps of my own**, one written after
   `qwen3.6:27b` was released, to test whether the scores come from memorization.

**Scoring rule (updated 2026-12-08).** Only names a developer wrote are scored. Besides
names containing `$`, this now excludes the members Kotlin generates for lambdas and
coroutines (`invoke`, `invokeSuspend`, `create`, `label`, `result`, `emit` inside a class
like `Foo$load$1`) and the `INSTANCE`/`Companion` fields of Kotlin `object`s and companion
objects. These are 6% of all names, and models recover them far more easily (qwen3.6:
72% exact vs 30% on developer-written names), so counting them inflated the results,
most of all for Kotlin apps. The rule is context-aware: a developer's own `create()`
method or `result` field, or a Java singleton's `INSTANCE`, still counts. All numbers
below use it, except where marked (JOURNEY.md §27).

How we got here, including the bugs that produced wrong numbers along the way, is in
[JOURNEY.md](JOURNEY.md).

## Headline

- **Names:** across 10 whole apps, recovered names have semantic similarity
  **0.59–0.80** to the originals, and **5–42%** are exactly right.
- **Recompilation:** after renaming every class, **81–100%** of the decompiled files
  that compiled before still compile (8 of 10 apps at 84%+). The compiler safety net
  lifts that to 86–100% on every app except Fossify Notes (81%).
- **Kotlin apps score much higher than Java apps**: exact match 33% vs 12% (group
  means). It isn't mainly string-literal leakage. On names that appear in no string,
  Kotlin apps still reach 18–38% vs 5–16% for Java. In Catima, the one app with
  hand-written code in both languages, `.kt` classes score 24.8% vs 16.7% for `.java`.
- **The context pipeline gives no reliable gain.** AST slicing (B2) gives one large gain
  (Fossify Notes, **+11 pts** exact match), but it comes from a single generated class
  (the settings screen's ViewBinding), and with classes resampled its interval includes
  zero (§11). TODO gains +1.5 pts with the CI touching 0. On the three Java/mixed apps
  the effect is within ±1 pt. SDK anchors (B3) show **no consistent benefit**, and on
  Fossify they cancel the slicing gain.
- **A newer model helps a lot.** On the same 17,049 names, `qwen3.6:27b` gets
  **+7.6 points** more exactly right than `qwen2.5-coder:32b` (95% CI +7.0 to +8.1;
  significant on 9 of 10 apps), with no loss in recompilation: **27.8%** exact on average
  over the 10 apps. Its confidence is also meaningful: the half of its names it rates
  ≥ 0.95 are **48%** exactly right. The newer *coder* model, `qwen3-coder:30b`, gains
  nothing significant (+0.2 points, §9).
- **Not memorization.** On my own app, written after `qwen3.6:27b` was released,
  51% of names come back exactly right, and on names never in a string (33%) it matches
  the public Kotlin apps (§10).

## 0. At scale: every class of 10 apps

**Setup.** As in the ablation (below), except that every class with obfuscated
identifiers is named, not just the 25 largest, with one setup (B2) and one run per
app (repeats were identical at temperature 0). The apps:

- the ablation's five, plus Termux and Simple Keyboard (Java), Taskbar (Java in the
  evaluated module), Notally and Material Files (Kotlin);
- each app ran on its own Unity GPU (`tools/name_all.py`, resumable per class);
- recompilation uses the re-assembler at tag `eval-v6`.

| App | Lang | Classes | Names scored | Similarity | Exact | Exact, convention-free | Still compiles | With safety net |
|---|---|---|---|---|---|---|---|---|
| Simple Keyboard | Java | 182 | 1,373 | 0.594 | 5.2% | 5.3% | 83.7% | 86.2% |
| Markor | Java | 328 | 2,157 | 0.633 | 8.1% | 11.0% | 91.8% | 95.7% |
| Taskbar | Java | 222 | 844 | 0.659 | 12.4% | 12.9% | 89.0% | 92.4% |
| Termux | Java | 64 | 316 | 0.679 | 16.5% | 18.0% | 100% | 100% |
| Aegis | Java | 497 | 2,293 | 0.728 | 16.2% | 29.4% | 84.4% | 87.7% |
| Catima | Mixed | 239 | 1,060 | 0.716 | 19.1% | 19.8% | 86.8% | 89.7% |
| Notally | Kotlin | 341 | 1,093 | 0.724 | 22.8% | 27.0% | 95.7% | 95.7% |
| Material Files | Kotlin | 1,886 | 6,650 | 0.728 | 31.7% | 32.2% | 91.9% | 94.3% |
| TODO (Compose) | Kotlin | 308 | 445 | 0.750 | 35.7% | 38.6% | 90.0% | 98.3% |
| Fossify Notes | Kotlin | 130 | 825 | 0.801 | 41.7% | 45.1% | 81.1% | 81.1% |

"Still compiles" counts files that compiled before renaming (Material Files: 918 of
1,891 decompiled files; Fossify: 37 of 131). The safety-net values for Simple Keyboard
and Material Files were corrected on 2026-11-13 (85.5% → 86.2%, 93.6% → 94.3%): they had
been computed before the reserved-word fix, and re-running every app reproduced all
other values exactly (JOURNEY.md §26).

| Group | Apps | Similarity | Exact | Exact, convention-free | Still compiles | With safety net |
|---|---|---|---|---|---|---|
| Java | 5 | 0.658 | 11.7% | 15.3% | 89.8% | 92.4% |
| Mixed | 1 | 0.716 | 19.1% | 19.8% | 86.8% | 89.7% |
| Kotlin | 4 | 0.751 | 33.0% | 35.7% | 89.7% | 92.3% |

**What changes at full scale.**

- **The 25-class sample was representative for three of five apps.** Full-app
  similarity is within ±0.012 of the sample's for Markor, Catima and Fossify. It's
  lower for Aegis (0.762 → 0.728, exact 20.5% → 16.2%), whose smaller classes are
  harder. The big drop is TODO (0.811 → 0.750, exact 52.9% → 35.7%): its largest
  classes are data and ViewModel classes whose names leak through `toString()`, so
  the sample flattered it.
- **Every Kotlin app beats every Java app on exact match**, and twice as many apps
  keep the group gap the ablation found (33% vs 12%).
- **Leakage still doesn't explain the gap.** Excluding names visible in a string
  literal, exact match is 4.5–16.0% for the Java apps and 18.5–37.7% for the Kotlin
  apps.
- **Recompilation is harder at full scale.** Naming every class means far more
  cross-class references: overrides, inherited members, static fields. The first full
  run kept only 43–70% of files compiling and exposed a series of re-assembler bugs
  (JOURNEY.md §24). After fixing them, every app keeps 81%+ raw. The last outlier,
  Taskbar (65% at first), came from the model naming one constant `default`, a Java
  keyword: a syntax error in the app's central utility class failed every file using
  it. Proposed names are now checked against Java's reserved words (JOURNEY.md §25).
- **Generated code inflates per-class language splits.** In the Kotlin apps, the
  `.java` classes are generated (ViewBinding, Room, Hilt). ViewBinding fields are
  bound via `findViewById(R.id.note_title)`, so their names are nearly given away
  (Fossify's `.java` classes: 62% exact). Only Catima's split compares hand-written
  code in both languages.

## Ablation setup (25 largest classes, 5 apps)

| | |
|---|---|
| Apps | Markor (Java), Aegis Authenticator (Java), Catima (Java + Kotlin), Fossify Notes (Kotlin), Android architecture-samples TODO app (Kotlin, Compose) |
| Obfuscation | the app's own compiled classes → R8 with `samples/r8-rules-app.pro` (rename only; no shrinking/optimisation) → `classes.dex` + `mapping.txt` |
| Decompiler | JADX 1.5.6, `--rename-flags none`, Kotlin-metadata name restoration disabled |
| Leak stripping | `@DebugMetadata`, `@SourceDebugExtension`, Hilt aggregation/qualifier metadata, Compose trace strings are removed from the model input. Runtime strings (`toString()`, Hilt ViewModel keys) are kept, since real release APKs ship them. |
| Classes named | the 25 most identifier-rich classes per app (`--max-classes 25`) |
| Naming model | `qwen2.5-coder:32b` via Ollama, context 32k tokens, temperature 0, on a Unity HPC GPU |
| Setups | B0 raw JADX · B1 class only · B2 + AST slicing (callers/callees, call sites) · B3 + SDK anchors |
| Repeats | 3 per setup. At temperature 0 on the GPU, repeats were **identical**. A repeat where a class failed to return (cold-start timeout) is excluded and marked. |
| Similarity | cosine similarity of `nomic-embed-text` embeddings, predicted vs true name |
| Recompilation | OpenJDK 21 `javac`, classpath = `android.jar` + the app's resolved Gradle dependencies + generated `R.jar` |
| Code | naming runs from tag `eval-v3` (plus run-harness fixes: warm-up request, longer timeout, lock file; prompts and parsing unchanged). Recompilation uses the final re-assembler (tag `eval-v4`), which changes only how renames are written back, not which names are proposed. |

### Metric definitions

- **Semantic similarity**: mean cosine similarity between the embeddings of each
  predicted name and its true name. It rewards near-synonyms (`VaultManager` vs
  `VaultRepository`).
- **Exact match**: fraction of identifiers whose predicted name equals the original.
- **Scored (n)**: identifiers that matched a ground-truth entry. Compiler-generated
  names are excluded because no developer chose them: names with `$` (`$stable`,
  `copy$default`), lambdas, and Kotlin's generated lambda/coroutine members and
  `INSTANCE`/`Companion` fields (see the scoring rule at the top;
  `dex_deob/validation/metrics.py:is_compiler_generated`).
- **Recompilability**: of the decompiled files that compile **before** renaming, the
  fraction that still compile **after**. Files that don't compile even before (common:
  decompiled Kotlin isn't always valid Java) can't measure anything, so they're excluded.
- **Safety net**: the re-assembler compiles the result and rolls back the renames in
  any class that broke. "Rolled back" counts those renames.

## 1. Naming quality

| App | Lang | Scored (n) | Similarity B1 / B2 / B3 | Exact match B1 / B2 / B3 |
|---|---|---|---|---|
| Markor | Java | 826 | 0.641 / 0.645 / 0.641 | 8.2% / 8.0% / 6.8% |
| Aegis | Java | 673 | 0.764 / 0.762 / 0.767 | 21.1% / 20.5% / 21.7% |
| Catima | Mixed | 550 | 0.721 / 0.725 / 0.718 | 18.6% / 18.2% / 18.6% |
| Fossify Notes | Kotlin | 405 | 0.769 / **0.791** / 0.764 | 32.6% / **42.7%** / 32.1% |
| TODO (Compose) | Kotlin | 208 | **0.813** / 0.811 / 0.811 | 51.0% / **52.9%** / 52.4% |

These per-setup values were scored with the earlier rule (only `$` names excluded):
re-scoring similarity needs the embedding model, and the Kotlin-generated names are few
here (5–8 per run in Catima, Fossify and TODO, the same names in every setup). The
ablation steps (§3), leakage (§4a) and convention-free (§4b) numbers use the current
rule; under it TODO's B1/B2/B3 exact match is 50.5% / 52.0% / 52.0%.

Std over repeats is 0.000 everywhere except Catima B2 (±0.001). B1 on Markor and Catima
excludes one repeat where a class timed out during model loading.

**By language group** (mean of per-app means):

| Group | Similarity B1 / B2 / B3 | Exact match B1 / B2 / B3 |
|---|---|---|
| Java (2 apps) | 0.703 / 0.704 / 0.704 | 14.7% / 14.3% / 14.2% |
| Mixed (1 app) | 0.721 / 0.725 / 0.718 | 18.6% / 18.2% / 18.6% |
| Kotlin (2 apps) | 0.791 / **0.801** / 0.787 | 41.8% / **47.8%** / 42.2% |

## 2. Recompilability

Recompilability is the same across setups and repeats (they rename largely the same
identifiers), so it's reported once per app.
These figures use the re-assembler at `eval-v4`. The full-app run (§0) later exposed and
fixed more re-assembler bugs (`eval-v5`).

| App | Lang | Decompiled files that compile | After renaming | With safety net | Renames rolled back |
|---|---|---|---|---|---|
| Markor | Java | 184 of 329 | 182 (98.9%) | 183 (99.5%) | 85 of 870 |
| Aegis | Java | 269 of 497 | 258 (95.9%) | 259 (96.3%) | 50 of 760 |
| Catima | Mixed | 136 of 243 | 122 (89.7%) | 126 (92.7%) | 71 of 629 |
| Fossify Notes | Kotlin | 37 of 131 | 34 (91.9%) | 35 (94.6%) | 26 of 520 |
| TODO (Compose) | Kotlin | 60 of 310 | 60 (100%) | 60 (100%) | 0 of 303 |

The remaining breaks are cases where the re-assembler can't resolve which declaration a
name refers to, for example a single-letter name that is both a package and a class
(`c.d`). The safety net rolls back the renames of any class that breaks, which recovers
1–4 more files per app. It can't reach 100% because rollback works per class: a break
caused by a rename in another class can survive it.

## 3. Ablation: does the context pipeline help?

Because repeats are identical, "± std over repeats" says nothing about whether a B1→B2
difference is real. The uncertainty that matters is **which identifiers happened to
be in the sample**. So each step is tested as a paired difference over the identifiers
both setups named, with a 95% bootstrap CI (exact match):

| App | Lang | B2 − B1 (AST slicing) | B3 − B2 (SDK anchors) | B3 − B1 (both) |
|---|---|---|---|---|
| Markor | Java | −0.2% [−1.1, +0.6] | **−1.2% [−2.2, −0.4]** | **−1.5% [−2.5, −0.5]** |
| Aegis | Java | −0.6% [−2.1, +0.9] | **+1.2% [+0.1, +2.4]** | +0.6% [−0.4, +1.8] |
| Catima | Mixed | −0.2% [−1.1, +0.6] | +0.2% [−0.6, +1.1] | +0.0% [−0.9, +0.9] |
| Fossify Notes | Kotlin | **+10.8% [+7.3, +14.5]** | **−11.0% [−14.8, −7.8]** | −0.3% [−2.0, +1.8] |
| TODO (Compose) | Kotlin | +1.5% [+0.0, +3.5] | +0.0% [+0.0, +0.0] | +1.5% [+0.0, +3.5] |

Bold = interval excludes zero.

**Reading.**
- **AST slicing (B2)** is the one step with a large gain: +11 pts on Fossify Notes.
  §11 shows it comes from one generated class and is not significant once whole classes
  are resampled.
  TODO gains +1.5 pts, but its interval reaches zero. (Under the earlier scoring rule,
  which also counted 8 Kotlin-generated names per run, TODO's +1.9 [+0.5, +3.8] was
  significant.) On
  the two Java apps and Catima it changes little, because a 32k-token window already
  holds most of each class, and their callers add little that the class body doesn't say.
- **SDK anchors (B3)** don't help consistently: small gains on Aegis, small losses on
  Markor, and on Fossify they undo the slicing gain. The anchors take up prompt space,
  but we haven't isolated why they hurt Fossify.
- **B3 vs B1**, the full pipeline vs the naive prompt, is within ±1.5 pts on every app.

So the proposal's hypothesis (slicing + anchors beats a naive prompt) is **not supported
as a general result** on this corpus. Slicing helps on some apps; anchors as implemented
don't.

## 4. Why Kotlin apps score higher

The Java/Kotlin gap is the largest effect in the evaluation, so we checked three
explanations.

**(a) String-literal leakage.** R8 never rewrites string contents, so names survive in
literals such as Kotlin data-class `toString()` (`"LocalTask(id=" + …`). We split
identifiers by whether their true name appears in a string literal of the decompiled
class (B2):

| App | Lang | Identifiers visible in a literal | Exact on those | Exact on the rest |
|---|---|---|---|---|
| Markor | Java | 3.1% | 26.9% | 7.4% |
| Aegis | Java | 2.1% | 42.9% | 20.0% |
| Catima | Mixed | 13.2% | 52.8% | 13.1% |
| Fossify Notes | Kotlin | 13.0% | 67.3% | 39.2% |
| TODO (Compose) | Kotlin | 45.0% | 64.4% | 41.8% |

Leaked names are recovered 1.5–4× more often, and they're far more common in the Kotlin
apps (45% in TODO). But **the gap remains on the non-leaked identifiers** (39–42% vs
7–20%), so leakage inflates the Kotlin numbers without explaining the gap. This leakage
is realistic: an attacker reading a production APK sees the same strings.

**(b) Naming convention.** Aegis and Markor name fields `_context`, `_isNew`, so a
semantically perfect `context` scores as a miss. Ignoring leading/inner underscores and
case:

| App | Lang | Exact B2 → convention-free |
|---|---|---|
| Markor | Java | 8.0% → 10.4% |
| Aegis | Java | 20.5% → **33.3%** |
| Catima | Mixed | 18.2% → 18.4% |
| Fossify Notes | Kotlin | 42.9% → 46.6% |
| TODO (Compose) | Kotlin | 52.0% → 52.0% |

This narrows the gap (Java mean 14% → 22%, Kotlin 47% → 49%) but doesn't close it.
Similarity already gives credit for these cases.

**(c) Language vs app.** R8 records each class's source file, so exact match can be
split by `.java`/`.kt` inside one app. Only **Catima** has hand-written classes in both
languages: **17.6%** (.java, 15 classes) vs **20.5%** (.kt, 10 classes) at B3, a small
gap. In TODO and Fossify the few `.java` classes are generated code (Hilt, Room,
ViewBinding), so they aren't a fair comparison.

**Conclusion.** Most of the gap is about **the apps**, not the language as such: class
size and style (Markor's classes are large, with many similar fields and constants),
naming conventions, and how much each app spells out its own names in strings.
Idiomatic Kotlin also tends toward conventional names (`isLoading`, `taskId`, property
getter/setter pairs) that a model guesses easily. With five apps, these can't be fully
separated.

## 5. Qualitative examples (B2)

| App | Exact recoveries | Close, not exact (predicted → truth) | Wrong |
|---|---|---|---|
| Markor | `onCreateOptionsMenu`, `EXTRA_DOCUMENT`, `FORMAT_ORGMODE` | `canSaveDocument` → `isUnsaved`; `viewHeightPreferenceKey` → `PREF_PREFIX_VIEW_HEIGHT` | `openFile` → `newItemCallback` |
| Aegis | `VaultManager`, `showErrorDialog`, `startDrag` | `getLastExportOrBackupDate` → `getLatestBackupOrExportTime`; `isNewEntry` → `_isNew` | `performEncryptionDecryption` → `salsaCore` |
| Fossify Notes | `NoteFragment`, `widgetShowTitle`, `setWidgetShowTitle` | `autosaveNotesEnabled` → `AUTOSAVE_NOTES`; `setUnlocked` → `setShouldShowLockedContent` | `createNoteEditor` → `toCommonBinding` |
| TODO | `isLoading`, `getUserMessage`, `networkToLocal`, `taskId` | `isTaskCompleted` → `isCompleted`; `activityComponentManager` → `componentManager` | `markAsCompleted` → `refresh` |

Many "misses" are useful to a human analyst: they describe what the code does, in
different words than the original author used. That's what semantic similarity rewards
and exact match doesn't.

## 6. Model choice (pilot, before the final runs)

Single runs on two apps, used to pick the naming model (scorer as in the final eval):

| Model | Context | TODO sim / exact | Markor sim / exact |
|---|---|---|---|
| `llama3:8b` | 8k | 0.683 / 29.2% | 0.495 / 3.1% |
| `llama3.1:8b` | 24k | 0.749 / 38.2% | 0.582 / 5.0% |
| `qwen2.5-coder:32b` | 32k | **0.813 / 52.4%** | **0.641 / 6.8%** |

The larger code model with the larger context was best on both apps, so all final runs
use it. Context size matters partly because Markor's large classes are truncated at 8k.
§9 later compares it against newer models on every class of all 10 apps.

## 7. Threats to validity

- **Ten apps, five in the ablation.** Per-app numbers are precise (hundreds to
  thousands of names each). The language comparison rests on 4–5 apps per group; the
  ablation on 1–2 per group.
- **The ablation uses 25 classes per app**, the most identifier-rich ones. §0 checks
  the naming results on every class: the sample held for three of five apps and
  flattered TODO. The ablation itself was not re-run at full scale.
- **Open-source apps may be in the model's training data.** The model could have seen
  these apps' original source during pretraining. We can't rule that out, so absolute
  exact-match numbers may be optimistic; comparisons between setups are less affected.
- **One model for the ablation.** It may come out differently with a weaker model,
  which could benefit more from extra context. §9 compares models on the full-app
  evaluation, but the B0–B3 ablation was not re-run with `qwen3.6:27b`.
- **A newer model may have memorized more.** TODO is Google's widely copied
  `architecture-samples` app. Leaving it out doesn't change the result (+7.6 points
  either way), and the gain holds on names that appear in no string literal. §10 tests
  memorization directly on an app written after the model's release; it is one app,
  so it doesn't rule out memorization of popular open-source code in general.
- **Our obfuscation, not the apps' own.** A stock release build keeps most app class
  names (Hilt/Compose keep rules), so we obfuscate the compiled classes with minimal
  rules. Real-world obfuscation is usually *weaker* than this.
- **Ground-truth leakage** was checked and stripped where it comes from
  decompiler/compiler metadata. The remaining runtime-string leakage is reported
  separately (§4a), not hidden.

## 8. Reproduction

```powershell
# 1. Build + obfuscate each app (docs/REALAPPS.md), giving <app>_ds/{classes.dex, mapping.txt}
# 2. Naming runs on a GPU (docs/UNITY.md), from tag eval-v3:
scripts\run_final_eval.ps1 -Apps markor,aegis,catima,fnotes,todo -NoRecompile
# 3. Offline scoring (embeddings) and recompilation from the saved renames:
python tools\score_from_renames.py --run <final_eval>\<app>__qwen2_5-coder_32b --mapping <app>_ds\mapping.txt --host <ollama>
python tools\recompile_from_renames.py --run <final_eval>\<app>__qwen2_5-coder_32b --classpath "<android.jar>;@<app>_ds_libs.txt" --only B0_r1,B3_r1
# 4. Tables
python tools\summarize_final.py --final <final_eval> --data <dir with <app>_ds> --out docs\final_tables.md
```

Full-app evaluation (§0), from tag `eval-v6`:

```bash
# On Unity: one GPU job per app; each runs the model server and the naming in the
# same job, saves every class as it finishes (resubmit to resume), then scores.
sbatch --export=ALL,APPS="markor" scripts/unity_name_all.sbatch
# Locally: recompilation, then the tables
python tools/recompile_from_renames.py --run <full_eval>/<app>__qwen2_5-coder_32b --classpath "<android.jar>;@<app>_ds_libs.txt" --only B2_r1
python tools/summarize_full.py --full <full_eval> --data <dir with <app>_ds> --out docs/full_tables.md
```

The raw archives in `results/` hold the scores as first computed. To apply the current
scoring rule (§ top) without the embedding model, filter the saved per-name scores
before building the tables:

```bash
python tools/rescore_per_name.py --mapping <app>_ds/mapping.txt --run <full_eval>/<app>__<model> [--run ...]
```

## 9. Does a newer model help?

**Setup.** The full-app evaluation (§0) repeated with two newer Qwen models: every
class of all 10 apps, B2, temperature 0, same prompts, scorer and re-assembler. All
three models were recompiled against the same library jars. Each model named almost
exactly the same identifiers (coverage ≥ 98.5%), so the comparison is **paired**:
per-name differences on the 17,049 names all models named, with 95% bootstrap CIs.

| App | Lang | Exact, qwen2.5-coder:32b | Exact, qwen3.6:27b | Difference (95% CI) | Still compiles, 2.5 → 3.6 |
|---|---|---|---|---|---|
| Simple Keyboard | Java | 5.2% | 9.1% | **+3.9** [+2.5, +5.5] | 83.7% → 82.4% |
| Markor | Java | 8.1% | 11.0% | **+2.9** [+1.7, +4.2] | 91.8% → 91.3% |
| Taskbar | Java | 12.4% | 18.3% | **+4.9** [+3.0, +7.0] | 89.0% → 87.6% |
| Termux | Java | 16.5% | 16.8% | +0.3 [−3.5, +4.1] | 100% → 100% |
| Aegis | Java | 16.2% | 22.4% | **+6.2** [+4.8, +7.6] | 84.4% → 84.4% |
| Catima | Mixed | 19.1% | 33.9% | **+14.8** [+12.3, +17.5] | 86.8% → 89.0% |
| Notally | Kotlin | 22.8% | 29.3% | **+6.6** [+4.3, +9.0] | 95.7% → 99.1% |
| Material Files | Kotlin | 31.7% | 41.1% | **+9.4** [+8.5, +10.3] | 91.9% → 89.5% |
| TODO (Compose) | Kotlin | 35.7% | 41.3% | **+5.6** [+2.2, +9.2] | 90.0% → 86.7% |
| Fossify Notes | Kotlin | 41.7% | 55.3% | **+13.5** [+10.4, +16.6] | 81.1% → 86.5% |
| **All 10 apps (pooled)** | | | | **+7.6** [+7.0, +8.1] | mean 89.4% → 89.6% |

- **`qwen3.6:27b` is better on 9 of 10 apps** (Termux, the smallest app, is a tie). The
  gain is largest on Kotlin apps (group mean 33.0% → 41.8%) but real on Java too
  (11.7% → 15.3%). Similarity rises everywhere (+3.3 points pooled). Averaged over the
  apps, exact match goes from 20.9% to **27.8%**, similarity from 0.701 to 0.732.
- **It's not just copying strings.** On names that appear in no string literal,
  exact match rises from 19.1% to 26.2%.
- **It's not one famous app.** Without TODO, the pooled gain is +7.6 [+7.0, +8.2].
- **Recompilation is unchanged** (mean 89.4% → 89.6% raw, 92.1% → 92.4% with the
  safety net): better names don't break more code.
- **Its confidence means something.** When `qwen2.5-coder:32b` says 1.0, it is right
  28% of the time; `qwen3.6:27b` at 1.0 is right 85% of the time. Keeping only names
  rated ≥ 0.95 keeps half of `qwen3.6`'s names (49%), and 47.7% of those are exactly
  right (vs 13.3% for the rest). This makes the confidence usable as a filter for an analyst.
- **The newer coder model barely helps.** `qwen3-coder:30b` (a mixture-of-experts model
  with ~3B active parameters) gains +0.2 points [−0.3, +0.7], no significant change,
  and is not used further.

`qwen3.6:27b` is now the default model. Everything else, per kind, per language,
agreement between models and the full calibration table, is in
[model_comparison.md](model_comparison.md).

```bash
# Unity: name all 10 apps with a model, ~150 classes per GPU job (sharded)
bash scripts/unity_compare_models.sh "qwen3.6:27b"
# Locally: recompile against the frozen library jars, then compare
python tools/recompile_from_renames.py --run <full_eval>/<app>__qwen3_6_27b --classpath "<android.jar>;@<app>_frozen_libs.txt" --only B2_r1 --out-name recompile_cmp.json
python tools/compare_models.py --full <full_eval> --models qwen2_5-coder_32b qwen3_6_27b qwen3-coder_30b --labels qwen2.5-coder:32b qwen3.6:27b qwen3-coder:30b --exclude "TODO (Compose)"
```

## 10. Code the model can't have seen: my own apps

**Why.** The ten apps are public, so `qwen3.6:27b` may have seen their source in
training (§7). The direct test is an app it can't have seen.

**Setup.** Two of my own apps, built, obfuscated and named exactly like the others
(every class, B2, `qwen3.6:27b`, frozen library jars for recompilation):

- **My Rings** (Kotlin + Compose, a companion app for a smart ring), commit `e9ba1fa`.
  Its first commit is 2026-10-20, six months after `qwen3.6:27b` was released (April 2026).
- **RootMasterApp** (Kotlin), commit `511b218`, April 2026.

| App | Classes | Names scored | Compiler-generated, excluded | Similarity | Exact | Exact, never in a string | Still compiles | With safety net |
|---|---|---|---|---|---|---|---|---|
| My Rings | 430 | 1,004 | 396 of 1,400 | 0.767 | **50.7%** | 33.3% (n=621) | 80 of 95 (84.2%) | 82 of 95 (86.3%) |
| RootMasterApp | 295 | 40 | 296 of 336 | 0.748 | 35.0% | 33.3% (n=21) | 3 of 4 | 3 of 4 |

- **No sign that memorization inflated the public results.** My Rings scores 51% exact
  over all names. The fairer comparison is names that appear in no string literal
  (38% of My Rings' names are visible in one, more than any public app): 33%, close to
  the public Kotlin apps' 37% (per-app mean). Exact recoveries include `totalSleepMin`,
  `recoveryIndexH` and `RingManager`; a typical miss is `calculateStandardDeviation` for
  a function I named `sd`.
- **Confidence works here too.** Names rated ≥ 0.95 (51% of names) are 68.2% exactly
  right, vs 32.3% for the rest.
- **RootMasterApp is too small to say much**: 88% of its names are compiler-generated
  (it is mostly lambdas and coroutines), leaving 40 names I wrote, and only 4 of its
  296 decompiled files compile before renaming. Under the earlier scoring rule it
  scored 90.5% exact, which is how the compiler-generated names were noticed.
- **One unseen app is one data point.** It shows the method works on new code; it
  doesn't prove the public-app numbers carry no memorization at all.

Raw data: `results/new_apps_raw.tar.xz` (datasets, renames, per-name scores,
recompilation results).

## 11. Robustness checks on the saved results

These use only the saved runs; no model was run again.

**Class-level confidence intervals.** The intervals above resample single names, but
names in one class are related, so those intervals are too narrow.
`tools/cluster_ci.py` resamples whole classes (top-level class, inner classes included)
within each app instead. Full tables: [cluster_ci.md](cluster_ci.md).

| Comparison | Δ exact | 95% CI, names resampled | 95% CI, classes resampled |
|---|---|---|---|
| qwen3.6:27b − qwen2.5-coder:32b (17,049 names, 2,849 classes) | +7.6 | [+7.0, +8.1] | [+6.5, +8.6] |
| qwen3-coder:30b − qwen2.5-coder:32b | +0.2 | [−0.3, +0.7] | [−0.8, +1.3] |
| Fossify Notes, B2 − B1 (399 names, 25 classes) | +10.8 | [+7.5, +14.5] | [−2.4, +30.6] |
| Fossify Notes, B3 − B2 | −11.0 | [−14.8, −7.8] | [−31.0, +1.4] |
| Markor, B3 − B2 | −1.2 | [−2.2, −0.4] | [−2.7, −0.2] |

- The model gain holds: with classes resampled it still excludes zero on 9 of 10 apps
  (Termux is the exception, as before).
- **The Fossify slicing gain is one class.** B2 gets a net 43 more names right than B1:
  +44 in `ActivitySettingsBinding` (a generated ViewBinding with 46 names), whose call
  sites show that its fields share a `settings` prefix (`savingLabel` →
  `settingsSavingLabel`), and −1 across the other 24 classes. With classes resampled the interval includes zero, so
  the ablation shows **no reliable benefit** from either context step. Markor's small
  loss from SDK anchors is the only step that stays significant.

**A non-LLM baseline.** `tools/type_name_baseline.py` names each field after its
declared type when that type is a readable class (`TextView` → `textView`), since R8
renames fields but not library types. On the 7,266 fields scored with `qwen3.6:27b`
it applies to 38% and gets **3.1%** exactly right, against **29.6%** for the model (on
the fields where it applies: 8.1% vs 39.6%). Full table: [baseline.md](baseline.md).

```bash
python tools/cluster_ci.py --full <full_eval> --models qwen2_5-coder_32b qwen3_6_27b qwen3-coder_30b \
    --ablation <extracted results/final_eval_raw.tar.xz>/final_eval_raw --out docs/cluster_ci.md
python tools/type_name_baseline.py --full <full_eval> --model qwen3_6_27b --out docs/baseline.md
```

A paper-style write-up of all results is in [paper/](../paper/).

---

# Appendix: early proof-of-concept on a synthetic corpus (superseded)

The experiments below come from the first weeks: two small synthetic apps, ~5 scored
identifiers each, run on a CPU. They showed that the pipeline runs end to end. Their
numbers are **not comparable** to the final evaluation: different models and scale, and
they predate several scorer fixes (JOURNEY.md §13). The large run-to-run variance noted
here came from scoring ~5 identifiers on a CPU backend. On the GPU at temperature 0,
with hundreds of identifiers per app, repeats were identical.

### Experiment 1 — Re-assembler: flat name map vs AST binding pass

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

### Experiment 2 — Phase 2 model comparison (AST pipeline)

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

### Experiment 3 — B0–B3 ablation across a 2-app corpus (llama3:8b)

The proposal's core evaluation: does AST slicing (B2) and SDK-anchor injection (B3)
improve recovery over a naive prompt (B1)? Run with `tools/run_corpus.py` (builds each
app with R8, runs `tools/run_ablation.py`, averages per setup).

Corpus: `auth` (`samples/app_src`) and `store` (`samples/app2_src`).

| Setup | Context | auth sim | store sim | **mean sim** | Recompilability |
|---|---|---|---|---|---|
| B0 | Raw JADX (no renaming) | 0.00 | 0.00 | 0.00 | 1.0 |
| B1 | Naive LLM (class only) | 0.776 | 0.525 | **0.650** | 1.0 |
| B2 | + AST slicing (call sites) | 0.783 | 0.498 | 0.641 | 1.0 |
| B3 | + SDK anchors (full) | 0.783 | 0.498 | 0.641 | 1.0 |

**Finding — inconclusive on this corpus; the effect is within noise.** AST slicing helped
`auth` (+0.007) but hurt `store` (−0.026); the aggregate is essentially flat (−0.009).
SDK anchors added nothing on top of slicing here. The only robust result is that
**re-compilability stays 1.0 for every setup** (guaranteed by the AST re-assembler).

**Run-to-run variance is large, which dominates these deltas.** The same B1 config on
`auth` scored **0.44 in one run and 0.78 in another** — identical input and prompt. Even
at temperature 0 the Ollama backend is not bit-deterministic, and with only ~4–5 scored
identifiers per app a single name swings the mean by ~0.1–0.2. So **differences of a few
hundredths between B1/B2/B3 are not meaningful at this scale.**

> **Correction.** An earlier single run showed B2 at +0.09 over B1 and was written up as
> "the thesis holds." The 2-app corpus and the variance above show that was not robust —
> recorded here rather than left standing.

**What a sound ablation needs** (future work, aligns with the proposal's 15–20-app target):
(1) a **larger dataset** so n is big enough to separate signal from noise; (2) **multiple
seeds per configuration, averaged**, to control backend non-determinism; (3) a deliberate
mix of anchor-rich and anchor-poor classes, since anchors can only help where the class's
own body lacks them. The harness (`run_ablation.py` / `run_corpus.py`) already produces
these numbers end to end — only the dataset size is missing.

### Qualitative examples (llama3:8b, AST pipeline)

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

### Reproduction

```bash
python tools/build_dataset.py --src samples/app_src --rules samples/r8-rules.pro --out out/ds
python -m dex_deob run out/ds/classes.dex --out out/run --model <MODEL>
python -m dex_deob eval --out out/run --mapping out/ds/mapping.txt
```

### Raw data (CSV)

```
experiment,model,reassembler,recompilability,semantic_similarity,n_scored,naming_time_s
1,llama3:8b,flat,1.0,0.43,6,
1,llama3:8b,ast,1.0,0.42,6,
2,llama3:8b,ast,1.0,0.42,6,
2,qwen3:14b,ast,1.0,0.51,1,358
2,qwen3:14b-nothink,ast,1.0,0.45,6,61
2,gemma4:12b,ast,1.0,0.0,0,371
3,llama3:8b,B0-raw-auth,1.0,0.0,0,
3,llama3:8b,B1-naive-auth,1.0,0.7756,5,
3,llama3:8b,B2-slicing-auth,1.0,0.7828,5,
3,llama3:8b,B3-anchors-auth,1.0,0.7828,5,
3,llama3:8b,B0-raw-store,1.0,0.0,0,
3,llama3:8b,B1-naive-store,1.0,0.5246,4,
3,llama3:8b,B2-slicing-store,1.0,0.4984,4,
3,llama3:8b,B3-anchors-store,1.0,0.4984,4,
3,llama3:8b,B1-mean,1.0,0.6501,9,
3,llama3:8b,B2-mean,1.0,0.6406,9,
3,llama3:8b,B3-mean,1.0,0.6406,9,
```

(Experiment 3 reuses the `reassembler` column for the ablation setup+app label.)
