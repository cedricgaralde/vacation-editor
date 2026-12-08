#!/usr/bin/env bash
# One-command travel vlog: see `./make_vlog.sh --help` (the pipeline itself is pipeline/make_vlog.py).
set -euo pipefail
PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -x "$PROJECT/.venv/bin/python" ] || { echo "no venv: uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r pipeline/requirements.txt"; exit 1; }
exec "$PROJECT/.venv/bin/python" -I -X utf8 "$PROJECT/pipeline/make_vlog.py" "$@"
