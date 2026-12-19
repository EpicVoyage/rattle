#!/opt/homebrew/bin/bash
set -euo pipefail
cd /Volumes/StorSSD/rattle/scratch/w3-P2.4/root/rattle
export ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/scratch/w3-P2.4/antt-cache
source bootstrap/steps.sh
generate_sources
bash reference/mounts/generate.sh --check && echo mounts-check-ok
