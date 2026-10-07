# Running a stronger model on Unity (HPC) for Phase 2

Phase 2 talks to the model over HTTP, so a large model can run on a Unity GPU node
while the rest of the pipeline (JADX, slicing, re-assembly, `javac`) runs on your PC.
Two options: **vLLM** (OpenAI-compatible, best for big models) or **Ollama** (no code
change). Names/versions below follow the Unity docs — adjust the account, partition,
and module versions to your allocation.

> Sources: [Unity Slurm jobs](https://docs.unity.rc.umass.edu/documentation/jobs),
> [Unity GPUs](https://docs.unity.rc.umass.edu/documentation/tools/gpus/).

## Quick start — Ollama via Apptainer (the setup we actually use)

Unity has Apptainer at `/usr/bin/apptainer`, so the official Ollama container runs on a
GPU node with nothing to install. The script is [scripts/unity_ollama_gpu.sbatch](../scripts/unity_ollama_gpu.sbatch)
(account `pi_csc592_uri_edu`; image + models cached in `/work/pi_csc592_uri_edu/$USER/ollama`,
so only the first job downloads them).

```powershell
# 1. Copy the script once, then submit (from your PC)
scp scripts\unity_ollama_gpu.sbatch unity:~/dex_deob_unity/ollama_gpu.sbatch
ssh unity "cd ~/dex_deob_unity && sbatch ollama_gpu.sbatch"

# 2. Wait for the READY line, which gives the node and port
ssh unity "grep READY ~/dex_deob_unity/dexdeob-ollama-*.out"
#    READY NODE=gpu042 PORT=29562

# 3. Tunnel (leave this window open). Local 11435, since your own Ollama uses 11434.
ssh -N -L 11435:gpu042:29562 unity

# 4. In another window: point the pipeline at the tunnel
$env:OLLAMA_HOST = "http://localhost:11435"
python -u -m dex_deob run out\todo_ds\classes.dex --out out\todo_run --model llama3:8b --max-classes 25 -v
python -m dex_deob eval --out out\todo_run --mapping out\todo_ds\mapping.txt

# 5. When done, free the GPU
ssh unity "scancel -n dexdeob-ollama"
```

Why bother: on this PC Ollama falls back to **CPU** (GPU discovery fails), so naming a
large real-app class can take a minute or more. A Unity GPU is typically 10–50× faster
and can host bigger models (`ollama pull qwen2.5-coder:32b` with `--constraint=a100|l40s|h100`).

Queue tip: if the job sits in `PENDING (Priority)`, widen the accepted GPU types
(`scontrol update jobid=<id> Features="a100|l40s|v100|2080_ti|1080_ti|titan_x"`).

## GPU sizing (pick a `--constraint`)

| Model size | GPU | Notes |
|---|---|---|
| 7–14B (fp16) | `l40s` (48GB) or `a100` | fits on one GPU |
| 32B (fp16) | `a100` (80GB) | one 80GB GPU, or 2× smaller |
| 70B | 2× `a100` (80GB) | or a quantized (AWQ/GPTQ) build on one |

---

## Option A — vLLM (OpenAI-compatible)  ← recommended for 30–70B

`scripts/unity_vllm.sbatch` (create on Unity):

```bash
#!/bin/bash
#SBATCH -J vllm
#SBATCH -p gpu           # or gpu-preempt for <2h test runs
#SBATCH -t 08:00:00
#SBATCH --gpus=1
#SBATCH --constraint=a100
#SBATCH --mem=80G
#SBATCH -c 8
#SBATCH -o vllm-%j.out

module load conda/latest
conda activate vllm            # one-time: conda create -n vllm python=3.11 && pip install vllm

echo "NODE: $SLURMD_NODENAME"  # you need this hostname for the tunnel
python -m vllm.entrypoints.openai.api_server \
    --model Qwen/Qwen2.5-Coder-32B-Instruct \
    --served-model-name coder-32b \
    --port 8000 \
    --max-model-len 8192
```

Submit and find the node + port:

```bash
sbatch scripts/unity_vllm.sbatch
squeue --me                       # wait for state R (running)
grep NODE vllm-<jobid>.out        # e.g. NODE: gpu017
```

From your **PC**, tunnel to that node through the login host, then run the pipeline:

```bash
# laptop:8000  ->  login node  ->  gpu017:8000
ssh -N -L 8000:gpu017:8000 <user>@unity.rc.umass.edu

# in another terminal on your PC:
python -m dex_deob run out/ds/classes.dex --out out/run \
    --backend openai --api-base http://localhost:8000/v1 --model coder-32b --no-think
```

`--no-think` is still a good idea for reasoning models (it appends qwen's `/no_think`).
vLLM honours the `response_format` JSON schema the client sends, so the identifier map
stays structured.

---

## Option B — Ollama on Unity (zero code change)

```bash
#!/bin/bash
#SBATCH -p uri-gpu,gpu -t 08:00:00 --gpus=1 --constraint=a100 --mem=48G -c 8 -o ollama-%j.out
module load conda/latest
echo "NODE: $SLURMD_NODENAME"
export OLLAMA_HOST=0.0.0.0:11434
ollama serve &                    # if ollama isn't available, install to $HOME first
sleep 5
ollama pull qwen2.5-coder:32b
wait
```

Tunnel and run (the client already reads `OLLAMA_HOST`):

```bash
ssh -N -L 11434:gpu017:11434 <user>@unity.rc.umass.edu
OLLAMA_HOST=http://localhost:11434 \
    python -m dex_deob run out/ds/classes.dex --out out/run --model qwen2.5-coder:32b
```

---

## Embeddings for the similarity metric

`eval` computes similarity with an **embedding** model, which the big server may not
host. Simplest split: do the naming on Unity, then run `eval` locally with Ollama's
`nomic-embed-text` (it only needs the already-written `renames.json` plus `javac`):

```bash
python -m dex_deob eval --out out/run --mapping out/ds/mapping.txt \
    --backend ollama --model nomic-embed-text               # local embeddings
    # add --classpath <android.jar> when evaluating a real APK
```

(Or serve an embedding model with a second vLLM job and pass its `--api-base`.)

## Notes

- Compute nodes aren't directly reachable from your PC; the tunnel hops through the
  login node, which can reach the compute node.
- Keep `--max-model-len` modest (our prompts are small) to fit KV cache.
- For a one-off quick test use `-p gpu-preempt -t 02:00:00`.
