#!/bin/sh
# Download (or resume) a model into the Hugging Face cache without starting the server.
# Files already finished are kept across interruptions (shutdown, Ctrl+C); a file cut off
# midway cannot be resumed and starts over, so this fetches one file at a time
# (each 6bit shard is about 5.3 GB): an interruption loses at most the file in progress.
#   ./download.sh                                    # the 6bit uncensored build
#   ./download.sh mlx-community/Qwen4-35B-A3B-4bit   # any other repository
set -eu
REPO="${1:-benthecarman/Qwen4-35B-A3B-uncensored-MLX-6bit}"
PY="$HOME/Library/Application Support/Splash-M1/current/python/bin/python3"
CACHE="${HF_HUB_CACHE:-${HF_HOME:-$HOME/.cache/huggingface}/hub}"
BLOBS="$CACHE/models--$(echo "$REPO" | sed 's|/|--|g')/blobs"

if pgrep -f snapshot_download >/dev/null; then
  echo "A download is already running; not starting another." >&2
  exit 1
fi
# Partial files left by a download that was cut off can never be reused: remove them.
if [ -d "$BLOBS" ]; then
  find "$BLOBS" -name '*.incomplete' -print -delete | sed 's/^/removed stale partial file: /'
fi
exec "$PY" -I -u -c '
import sys, time
from huggingface_hub import snapshot_download
t = time.time()
path = snapshot_download(sys.argv[1], max_workers=1)
print("DONE", path, f"{(time.time() - t) / 60:.1f} min")
' "$REPO"
