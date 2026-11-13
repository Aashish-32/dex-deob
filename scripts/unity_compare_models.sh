#!/bin/bash
# Name every class of all 10 apps with each given model, spread over as many GPUs as
# possible: each app is split into shards of about $PER_SHARD classes (largest
# classes are dealt round-robin, so shards get equal work) and every shard is its own
# GPU job. The last shard of an app to finish writes the renames file and scores it.
#
#   bash scripts/unity_compare_models.sh "qwen3.6:27b"
#   PER_SHARD=100 bash scripts/unity_compare_models.sh "qwen3.6:27b qwen2.5-coder:32b"
#   APPS_ONLY="materialfiles markor" bash scripts/unity_compare_models.sh "qwen3.6:27b"
#
# A ":nothink" suffix forces the reasoning phase off (automatic for qwen3.x). Models
# must already be in the Unity Ollama store (scripts/unity_fetch_models.sh).
S=$HOME/dex_deob_code/scripts/unity_name_all.sbatch
PER_SHARD=${PER_SHARD:-150}
# classes with obfuscated identifiers per app (from the full-app evaluation)
declare -A CLASSES=([materialfiles]=1888 [aegis]=502 [notally]=341 [markor]=330 [todo]=308
                    [catima]=240 [taskbar]=223 [simplekeyboard]=182 [fnotes]=130 [termux]=65)
APPS_LIST=${APPS_ONLY:-${!CLASSES[@]}}
for spec in ${1:?model list}; do
  model=$spec; nothink=""
  case $spec in *:nothink) model=${spec%:nothink}; nothink=1 ;; esac
  short=$(echo "$model" | tr -cd 'a-z0-9' | cut -c1-10)
  for app in $APPS_LIST; do
    n=$(( (CLASSES[$app] + PER_SHARD - 1) / PER_SHARD ))
    for ((i = 0; i < n; i++)); do
      sbatch --parsable -J "dd-$short-$app" \
        --export=ALL,APPS="$app",MODEL="$model",NOTHINK="$nothink",SHARD="$i/$n" "$S"
    done
    echo "$model $app: $n shard(s)" >&2
  done
done
