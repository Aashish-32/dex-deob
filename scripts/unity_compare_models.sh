#!/bin/bash
# Submit the full-app naming of all 10 apps for each model being compared, four GPU
# jobs per model (Material Files alone, the other nine apps in three groups), so
# the comparison finishes in about the time of the largest app.
#
#   bash scripts/unity_compare_models.sh "qwen3.6:27b:nothink qwen3-coder:30b qwen3.6:35b:nothink"
#
# A ":nothink" suffix turns off the reasoning phase (thinking models). Models must
# already be on the Unity Ollama store (pull them, or scripts/unity_fetch_models.sh).
S=$HOME/dex_deob_code/scripts/unity_name_all.sbatch
GROUPS_=("materialfiles" "aegis markor catima" "notally todo fnotes" "taskbar simplekeyboard termux")
for spec in ${1:?model list}; do
  model=$spec; nothink=""
  case $spec in *:nothink) model=${spec%:nothink}; nothink=1 ;; esac
  short=$(echo "$model" | tr -cd 'a-z0-9' | cut -c1-10)
  for g in "${GROUPS_[@]}"; do
    sbatch --parsable -J "dd-$short" --export=ALL,APPS="$g",MODEL="$model",NOTHINK="$nothink" "$S"
  done
done
