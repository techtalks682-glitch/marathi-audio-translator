#!/bin/bash
# Double-click this file to start Marathi Audio Translator.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1  # keep Python cache files out of this folder

# Python packages live outside the app folder, so the folder stays small.
SUPPORT="$HOME/Library/Application Support/Marathi Audio Translator"
VENV="$SUPPORT/venv"
mkdir -p "$SUPPORT"

if [ ! -x "$VENV/bin/python" ]; then
  echo "First-time setup: installing dependencies (a few minutes)..."
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.11 "$VENV" && uv pip install -r requirements.txt --python "$VENV/bin/python" || exit 1
  else
    python3 -m venv "$VENV" && "$VENV/bin/pip" install -r requirements.txt || exit 1
  fi
fi

exec "$VENV/bin/python" app.py
