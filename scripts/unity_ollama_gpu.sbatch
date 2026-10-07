#!/bin/bash
#SBATCH -J dexdeob-ollama
#SBATCH -p gpu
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
# llama3:8b needs ~6 GB VRAM, so any listed GPU works; for 30B+ models restrict
# --constraint to a100|l40s|h100.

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
$RUN ollama pull llama3:8b
$RUN ollama pull nomic-embed-text
echo "READY NODE=$(hostname) PORT=$PORT"
wait $SERVER
