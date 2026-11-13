#!/bin/bash
#SBATCH -J dexdeob-all
#SBATCH -p uri-gpu,gpu-highvram,gpu-preempt-highvram
#SBATCH -A pi_csc592_uri_edu
#SBATCH --gpus=1
#SBATCH --constraint=l40s|a100|h100|h200
#SBATCH --prefer=h100|h200|a100
#SBATCH --requeue
#SBATCH -c 8
#SBATCH --mem=60G
#SBATCH -t 24:00:00
#SBATCH -o %x-%j.out
# GPUs: any 48 GB+ card works for a 27-32B model; --prefer asks the scheduler for
# the fastest (H100/H200/A100) first. gpu-preempt-highvram may preempt us; --requeue
# restarts the job and naming resumes per class, so nothing is lost.

# Name every obfuscated class of the given apps with B2, then score them, entirely
# on the GPU node: the Ollama server and the client run in the same job, so the
# run doesn't depend on any SSH tunnel or the submitting laptop staying online.
# Resumable: resubmit the same command and finished classes are skipped.
#
#   sbatch --export=ALL,APPS="markor aegis" scripts/unity_name_all.sbatch
#   sbatch --export=ALL,APPS="markor",MODEL="qwen2.5-coder:32b" scripts/unity_name_all.sbatch  (old baseline)
#   sbatch --export=ALL,APPS="materialfiles",SHARD=2/6 scripts/unity_name_all.sbatch   (one of 6 GPUs on one app;
#       scripts/unity_compare_models.sh submits all shards; the last shard to finish scores the app)
# MODEL defaults to qwen3.6:27b, the best model so far (thinking is turned off
# automatically for qwen3.x). NOTHINK=1 forces it off for other thinking models.
#
# Expects (see docs/UNITY.md): code in ~/dex_deob_code, venv in ~/dexdeob-venv,
# unpacked results/final_eval_raw.tar.xz in $DATA.

set -u
WORK=/work/pi_csc592_uri_edu/$USER
CODE=$HOME/dex_deob_code
DATA=$WORK/final_eval_raw            # <app>/run/skeleton, <app>/dataset/mapping.txt
OUT=$WORK/final_eval_all             # results: <app>__<model tag>/
MODEL=${MODEL:-qwen3.6:27b}
TAG=$(echo "$MODEL" | tr ':.' '__')  # qwen2.5-coder:32b -> qwen2_5-coder_32b
THINKARG=""; [ -n "${NOTHINK:-}" ] && THINKARG="--no-think"
SIF=$WORK/ollama/ollama.sif
export APPTAINER_CACHEDIR=$WORK/ollama/apptainer-cache
export OLLAMA_MODELS=$WORK/ollama/models

PORT=$((20000 + SLURM_JOB_ID % 10000))
export APPTAINERENV_OLLAMA_HOST=127.0.0.1:$PORT
export APPTAINERENV_OLLAMA_MODELS=$OLLAMA_MODELS
HOST=http://127.0.0.1:$PORT
echo "NODE=$(hostname) PORT=$PORT GPU=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1) APPS=${APPS} MODEL=$MODEL"

mkdir -p "$OUT"
RUN="apptainer exec --nv -B /work $SIF"
$RUN ollama serve > "$OUT/ollama-$SLURM_JOB_ID.log" 2>&1 &
for i in $(seq 1 90); do curl -s "$HOST/api/tags" >/dev/null && break; sleep 2; done
for m in "$MODEL" nomic-embed-text; do
  # Compute nodes' downloads can fail; pre-pull on a CPU node if this keeps failing.
  $RUN ollama show "$m" >/dev/null 2>&1 || $RUN ollama pull "$m" >/dev/null 2>&1
  $RUN ollama show "$m" >/dev/null 2>&1 || { echo "MODEL $m NOT AVAILABLE; stopping"; exit 1; }
done
echo "SERVER READY $(date +%H:%M)"

source "$HOME/dexdeob-venv/bin/activate"
cd "$CODE"
for app in ${APPS}; do
  dest=$OUT/${app}__$TAG
  echo "== $app naming started $(date +%H:%M)"
  python -u tools/name_all.py --skeleton "$DATA/$app/run/skeleton" --out "$dest" --host "$HOST" \
    --model "$MODEL" $THINKARG --shard "${SHARD:-0/1}"
  rc=$?
  [ $rc = 4 ] && { echo "== $app shard ${SHARD} done; other shards still running"; continue; }
  [ $rc != 0 ] && { echo "== $app incomplete (rc=$rc); resubmit to retry"; continue; }
  echo "== $app scoring $(date +%H:%M)"
  python -u tools/score_from_renames.py --run "$dest" --mapping "$DATA/$app/dataset/mapping.txt" --host "$HOST"
  echo "== $app done $(date +%H:%M)"
done
echo "ALL DONE $(date +%H:%M)"
