#!/usr/bin/env bash
set -euo pipefail
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
DEST_DIR="${1:-/app/working/workspaces/default/active_skills/erpnext}"

echo "Installing ERPNext skill to $DEST_DIR"
mkdir -p "$DEST_DIR"
rsync -av --exclude='.git' "$SKILL_DIR/" "$DEST_DIR/"

# Install dependencies (optional; adapt to agent env)
if command -v pip3 >/dev/null 2>&1; then
  if [ -f "$DEST_DIR/requirements.txt" ]; then
    pip3 install -r "$DEST_DIR/requirements.txt"
  fi
fi

echo "Installation complete. Run a connectivity test by setting env vars and invoking skill_main.handle_intent('test_connect', {})"
