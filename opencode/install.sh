#!/usr/bin/env bash
# Install the SEOMEAT OpenCode integration.
#
# Usage (after cloning this repository):
#   bash opencode/install.sh
#
# The script links the bundle into ~/.config/opencode so that SEOMEAT's
# runtime resolves $PLUGIN_ROOT correctly, copies the router skill and the
# PreToolUse guard plugin, and leaves the bundle itself untouched.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OC_DIR="${OPENCODE_CONFIG_DIR:-$HOME/.config/opencode}"

if [[ ! -d "$REPO_DIR/skills/content-system-router" || ! -f "$REPO_DIR/director/scripts/director_runtime.py" ]]; then
  echo "error: $REPO_DIR does not look like a full SEOMEAT bundle checkout" >&2
  exit 1
fi

mkdir -p "$OC_DIR/skills" "$OC_DIR/scripts" "$OC_DIR/plugins"

# 1. Module skills: content-* symlinks into the bundle.
for d in "$REPO_DIR"/skills/content-*; do
  ln -sfn "$d" "$OC_DIR/skills/$(basename "$d")"
done

# 2. Router skill: the only auto-advertised entry point.
mkdir -p "$OC_DIR/skills/seomeat"
cp "$REPO_DIR/opencode/skills/seomeat/SKILL.md" "$OC_DIR/skills/seomeat/SKILL.md"

# 3. Director and runtime scripts resolved through $PLUGIN_ROOT.
ln -sfn "$REPO_DIR/director" "$OC_DIR/director"
ln -sfn "$REPO_DIR/scripts/super_uk_content_cli.py" "$OC_DIR/scripts/super_uk_content_cli.py"
ln -sfn "$REPO_DIR/scripts/seomeat_pretool_guard.py" "$OC_DIR/scripts/seomeat_pretool_guard.py"
ln -sfn "$REPO_DIR/scripts/seomeat_stop_guard.py" "$OC_DIR/scripts/seomeat_stop_guard.py"

# 4. Guard plugin (self-gates on an active Run Pack marker).
cp "$REPO_DIR/opencode/plugins/seomeat-guards.js" "$OC_DIR/plugins/seomeat-guards.js"

echo "SEOMEAT installed into $OC_DIR"
echo "Restart or reload OpenCode to pick up the plugin."
