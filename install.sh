#!/usr/bin/env bash
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILL_NAME="erpnext"

usage() {
  cat <<'EOF'
Usage:
  ./install.sh [TARGET_DIR]

If TARGET_DIR is provided, installs the skill to TARGET_DIR/erpnext.
If omitted, auto-detects common agent skill directories for OpenClaw, CoPaw,
and generic agentic runtimes.

Environment overrides:
  OPENCLAW_SKILLS_DIR  (e.g. /opt/openclaw/active_skills)
  COPAW_SKILLS_DIR     (e.g. /opt/copaw/active_skills)
  AGENT_SKILLS_DIR     (generic skills directory)
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

copy_skill() {
  local target_root="$1"
  local target_dir="$target_root/$SKILL_NAME"
  mkdir -p "$target_dir"
  rsync -a --delete --exclude='.git' --exclude='__pycache__' "$SKILL_DIR/" "$target_dir/"
  echo "Installed: $target_dir"

  if command -v pip3 >/dev/null 2>&1 && [[ -f "$target_dir/requirements.txt" ]]; then
    pip3 install -r "$target_dir/requirements.txt"
  fi
}

declare -a targets=()

if [[ -n "${1:-}" ]]; then
  targets+=("$1")
else
  [[ -n "${OPENCLAW_SKILLS_DIR:-}" ]] && targets+=("$OPENCLAW_SKILLS_DIR")
  [[ -n "${COPAW_SKILLS_DIR:-}" ]] && targets+=("$COPAW_SKILLS_DIR")
  [[ -n "${AGENT_SKILLS_DIR:-}" ]] && targets+=("$AGENT_SKILLS_DIR")

  common_paths=(
    "/app/working/workspaces/default/active_skills"
    "$HOME/.openclaw/active_skills"
    "$HOME/.copaw/active_skills"
    "$HOME/.local/share/agentic/active_skills"
    "$PWD/active_skills"
  )

  for p in "${common_paths[@]}"; do
    if [[ -d "$p" ]]; then
      targets+=("$p")
    fi
  done
fi

if [[ ${#targets[@]} -eq 0 ]]; then
  echo "No target skill directory found."
  echo "Set OPENCLAW_SKILLS_DIR / COPAW_SKILLS_DIR / AGENT_SKILLS_DIR"
  echo "or pass an explicit path: ./install.sh /path/to/active_skills"
  exit 1
fi

for t in "${targets[@]}"; do
  copy_skill "$t"
done

echo "Done. Validate with:"
echo "python3 -c \"from skill_main import handle_intent; print(handle_intent('test_connect', {}))\""
