#!/bin/bash
# Installs render/compare deps in cloud sessions (cached with the container after first run).
set -euo pipefail
[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || exit 0
python3 -c "import resvg_py, skimage, vtracer, pathops" 2>/dev/null && exit 0
python3 -m pip install --quiet --disable-pip-version-check -r "$CLAUDE_PROJECT_DIR/requirements.txt"
