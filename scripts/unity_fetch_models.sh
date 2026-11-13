#!/bin/bash
# Fetch Ollama models over IPv4 (Ollama's Go downloader insists on IPv6, unreachable on Unity).
# Writes blobs + manifest exactly where `ollama serve` (OLLAMA_MODELS) looks for them.
M=/work/pi_csc592_uri_edu/$USER/ollama/models
for spec in "$@"; do
  name=${spec%%:*}; tag=${spec#*:}
  man=$(curl -4 -sSfL -H "Accept: application/vnd.docker.distribution.manifest.v2+json" \
        "https://registry.ollama.ai/v2/library/$name/manifests/$tag") || { echo "FAIL manifest $spec"; continue; }
  digests=$(echo "$man" | python3 -c 'import json,sys;m=json.load(sys.stdin);print("\n".join([m["config"]["digest"]]+[l["digest"] for l in m["layers"]]))')
  ok=1
  for d in $digests; do
    hex=${d#sha256:}; f=$M/blobs/sha256-$hex
    [ -f "$f" ] && continue
    for try in 1 2 3 4 5 6; do
      curl -4 -sSfL -C - -o "$f.part" "https://registry.ollama.ai/v2/library/$name/blobs/$d" && break
      sleep 10
    done
    if [ "$(sha256sum "$f.part" | cut -c1-64)" = "$hex" ]; then mv "$f.part" "$f"; echo "blob ok $hex ($spec)"
    else echo "FAIL blob $d of $spec"; ok=0; fi
  done
  if [ $ok = 1 ]; then
    mkdir -p "$M/manifests/registry.ollama.ai/library/$name"
    printf '%s' "$man" > "$M/manifests/registry.ollama.ai/library/$name/$tag"
    echo "OK $spec"
  fi
done
echo FETCH DONE
