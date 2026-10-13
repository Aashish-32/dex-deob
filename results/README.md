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
