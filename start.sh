#!/bin/sh
# Splash-M1 (M1/M2 port) + Qwen4-35B-A3B (uncensored, MLX 6bit) + DFlash2 draft, 512K context.
# Reproduces https://x.com/iamcheyan/status/2129382327008858292 on an M1 Max 64GB.
# Listens on loopback only. Ctrl+C stops it. Override with env vars, e.g.
#   CONTEXT=32K ./start.sh
#   VISION=1 ./start.sh       # load the vision part too: image and PDF input (about 1 GB more)
#   LANES=4 ./start.sh        # requests run at once (default 2; each lane takes memory)
#   MODEL=mlx-community/Qwen4-35B-A3B-4bit ./start.sh   # the stock 4bit model (deleted here: downloads 32 GB first)
#   IDENTITY=0 ./start.sh     # serve the model's own chat template, no identity note
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
MODEL="${MODEL:-benthecarman/Qwen4-35B-A3B-uncensored-MLX-6bit}"
CONTEXT="${CONTEXT:-512K}"
PORT="${PORT:-8000}"
IDENTITY="${IDENTITY:-1}"
VISION="${VISION:-0}"
LANES="${LANES:-2}"

if [ "$VISION" = 1 ]; then
  INPUT=vision
else
  INPUT=text
  set -- --language-only "$@"
fi

# Tell the model what it is (identity.txt), through a copy of its own chat
# template; skipped when the model is not installed yet (its first start).
if [ "$IDENTITY" = 1 ] && python3 -I "$DIR/make_template.py" "$MODEL" "$CONTEXT" "$DIR/run/chat_template.jinja" "$INPUT"; then
  set -- --chat-template-file "$DIR/run/chat_template.jinja" "$@"
fi

exec splash-m1 serve \
  --model "$MODEL" \
  --max-context "$CONTEXT" \
  --max-concurrent-requests "$LANES" \
  --host 127.0.0.1 \
  --port "$PORT" \
  "$@"
