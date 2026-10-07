#!/bin/bash
#SBATCH -J dexdeob-ollama
#SBATCH -p uri-gpu,gpu
#SBATCH -A pi_csc592_uri_edu
#SBATCH --gpus=1
#SBATCH --constraint=a100|l40s|v100|rtx_8000|2080_ti|1080_ti|titan_x
#SBATCH -c 8
#SBATCH --mem=32G
#SBATCH -t 03:00:00
#SBATCH -o %x-%j.out

# Ollama server on a Unity GPU node for the dex_deob pipeline (Phase 2).
# Runs the official container via Apptainer: no installs, no root.
# Copy to Unity (e.g. ~/dex_deob_unity/) and submit with: sbatch ollama_gpu.sbatch
# Partition: uri-gpu (URI-owned A100/H100/L40S, uri_edu group only - starts far
# sooner than the shared gpu queue) with gpu as fallback.
# llama3:8b needs ~6 GB VRAM, so any listed GPU works. For 30B+ models or long
# context windows, override at submit time: sbatch --constraint="l40s|a100|h100" --mem=64G

WORK=/work/pi_csc592_uri_edu/$USER/ollama
export APPTAINER_CACHEDIR=$WORK/apptainer-cache
export OLLAMA_MODELS=$WORK/models
mkdir -p "$APPTAINER_CACHEDIR" "$OLLAMA_MODELS"

SIF=$WORK/ollama.sif
[ -f "$SIF" ] || apptainer pull "$SIF" docker://ollama/ollama:latest

# Per-job port so we never collide with another user on the same node.
PORT=$((20000 + SLURM_JOB_ID % 10000))
# The image sets its own OLLAMA_HOST, which beats plain exports inside Apptainer;
# APPTAINERENV_-prefixed variables override it.
export APPTAINERENV_OLLAMA_HOST=0.0.0.0:$PORT
export APPTAINERENV_OLLAMA_MODELS=$OLLAMA_MODELS
echo "NODE=$(hostname) PORT=$PORT GPU=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)"

# /work is not mounted in containers by default (only $HOME is): bind it.
RUN="apptainer exec --nv -B /work $SIF"
$RUN ollama serve &
SERVER=$!
for i in $(seq 1 60); do $RUN ollama list >/dev/null 2>&1 && break; sleep 2; done
# Models to pull: override at submit time, e.g.
#   sbatch --export=ALL,MODELS="llama3.1:8b qwen2.5-coder:32b nomic-embed-text" ...
for m in ${MODELS:-llama3:8b nomic-embed-text}; do $RUN ollama pull "$m"; done
echo "READY NODE=$(hostname) PORT=$PORT"
wait $SERVER
