# Raw data of the final evaluation

`final_eval_raw.tar.xz` (1.7 MB; 22 MB unpacked) holds everything the five-app
evaluation in [docs/RESULTS.md](../docs/RESULTS.md) was computed from, so every
number can be re-derived without the GPU.

```
final_eval_raw/
  <app>/                         markor, aegis, catima, fnotes, todo
    dataset/classes.dex          the R8-obfuscated app classes (pipeline input)
    dataset/mapping.txt          R8 mapping = ground truth
    run/skeleton/                JADX output the model saw (decompiled, obfuscated)
    run/renames_<setup>_r<k>.json  every proposed rename, per setup and repeat
    run/scores.json              similarity + exact match per run (score_from_renames.py)
    run/recompile.json           recompilability per run (recompile_from_renames.py)
    run/ablation*.json           in-run results, where the run finished (fnotes, catima)
  <app>_ds_libs.txt, todo_classpath.txt   library jars used for javac (absolute
                                 paths on the original machine; rebuild them with
                                 tools/prepare_real_app.py)
  logs/                          the GPU run logs
```

The `skin_*` output trees aren't included: they're the skeleton with the renames
applied, and `tools/recompile_from_renames.py` rebuilds them.

## Regenerate the report tables

```bash
tar -xJf results/final_eval_raw.tar.xz -C <dir>
# summarize_final expects <final>/<app>__qwen2_5-coder_32b and <data>/<app>_ds:
for a in markor aegis catima fnotes todo; do
  mkdir -p <dir>/final/${a}__qwen2_5-coder_32b <dir>/data/${a}_ds
  cp -r <dir>/final_eval_raw/$a/run/* <dir>/final/${a}__qwen2_5-coder_32b/
  cp <dir>/final_eval_raw/$a/dataset/* <dir>/data/${a}_ds/
done
python tools/summarize_final.py --final <dir>/final --data <dir>/data --out docs/final_tables.md
```

Re-scoring similarity needs `nomic-embed-text` (`tools/score_from_renames.py`).
Recompiling needs the libraries (`tools/recompile_from_renames.py`).

# Raw data of the full-app evaluation

`full_eval_raw.tar.xz` (2.2 MB) holds the full-app run (RESULTS.md §0: every class
of 10 apps, B2):

```
full_eval_raw/
  <app>/run/renames_B2_r1.json   every proposed rename
  <app>/run/scores.json          similarity + exact match
  <app>/run/recompile.json       recompilability, raw and with the safety net
  <app>/run/skeleton/, <app>/dataset/{classes.dex, mapping.txt}
                                 only for the 5 apps added in this run (termux,
                                 simplekeyboard, notally, taskbar, materialfiles);
                                 the other 5 are in final_eval_raw.tar.xz
  logs/                          the Unity job logs
```

To regenerate `docs/full_tables.md`, unpack both archives and lay each app out as
`<full>/<app>__qwen2_5-coder_32b/` (the JSON files plus `skeleton/`) and
`<data>/<app>_ds/` (the dataset files), then:

```bash
python tools/summarize_full.py --full <full> --data <data> --out docs/full_tables.md
```

Checked: this reproduces `docs/full_tables.md` exactly.

Note: the recompile values for Simple Keyboard and Material Files in this archive
predate the reserved-word fix; the corrected ones (RESULTS.md §0) are in
`model_comparison_raw.tar.xz` as `recompile_cmp.json`.

# Raw data of the model comparison

`model_comparison_raw.tar.xz` (0.9 MB) holds RESULTS.md §9: the full-app evaluation
for `qwen2.5-coder:32b`, `qwen3.6:27b` and `qwen3-coder:30b`.

```
model_comparison_raw/
  full_eval/<app>__<model>/
    renames_B2_r1.json           every proposed rename, with the model's confidence
    per_name_B2_r1.json          every scored name: predicted, true, similarity
    scores.json                  similarity + exact match
    recompile_cmp.json           recompilability against the frozen library jars
    recompile_eval_v6_orig.json  (baseline only) the eval-v6 file it replaced
  libs_lists/APP_COMMITS.txt     the exact commit of every app
  libs_lists/<app>_frozen_libs.txt  the library jars javac used (copied out of the
                                 Gradle cache into dexdeob_apps/libs; the jars
                                 themselves, 509 MB, are not in the repo)
  recompile_cmp.sh, freeze_libs.py, rebuild_*.sh   how the libraries were restored
```

The skeletons are in the two archives above. To regenerate `docs/model_comparison.md`,
lay each run out as `<full>/<app>__<model>/` with the JSON files plus `skeleton/`
(copied from the baseline's run), apply the current scoring rule (the archived
per-name files predate it; see RESULTS.md, "Scoring rule"), then compare:

```bash
for m in qwen2_5-coder_32b qwen3_6_27b qwen3-coder_30b; do
  python tools/rescore_per_name.py --mapping <app>_ds/mapping.txt --run <full>/<app>__$m
done   # for each app
python tools/compare_models.py --full <full> --models qwen2_5-coder_32b qwen3_6_27b qwen3-coder_30b \
    --labels qwen2.5-coder:32b qwen3.6:27b qwen3-coder:30b --exclude "TODO (Compose)"
```

The same rescoring step applies before `summarize_full.py` (full_tables.md). The
five-app ablation (`summarize_final.py`) needs none: it re-derives exact match from the
renames with the current rule.

# Raw data of the unseen-app test

`new_apps_raw.tar.xz` (0.9 MB) holds RESULTS.md §10: two of my own apps, every class,
B2, `qwen3.6:27b`.

```
new_apps_raw/
  <app>/dataset/{classes.dex, mapping.txt}   myrings, rootmaster
  <app>/run/renames_B2_r1.json   every proposed rename, with confidence
  <app>/run/per_name_B2_r1.json  scored names under the current rule
  <app>/run/per_name_B2_r1.orig.json, scores.orig.json
                                 the same before the compiler-generated-name rule
  <app>/run/scores.json, recompile_cmp.json, skeleton/
  <app>_frozen_libs.txt          library jars used for javac
  APP_COMMITS.txt                the exact commit of each app
```
