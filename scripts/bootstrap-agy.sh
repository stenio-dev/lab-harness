#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
TEMPLATE_FILE="$REPO_ROOT/docs/agy-settings.template.json"
TARGET_DIR="$HOME/.gemini/antigravity-cli"
TARGET_FILE="$TARGET_DIR/settings.json"

if [ ! -s "$TEMPLATE_FILE" ]; then
  echo "ERRO: template ausente ou vazio: $TEMPLATE_FILE" >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"

python3 - "$TEMPLATE_FILE" "$TARGET_FILE" "$HOME" "$REPO_ROOT" <<'PY'
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

template_path = Path(sys.argv[1])
target_path = Path(sys.argv[2])
home_dir = sys.argv[3]
workspace_dir = sys.argv[4]

data = json.loads(template_path.read_text(encoding="utf-8"))

def replace_placeholders(obj):
    if isinstance(obj, str):
        return (
            obj.replace("__HOME_DIR__", home_dir)
               .replace("__WORKSPACE_DIR__", workspace_dir)
        )
    if isinstance(obj, list):
        return [replace_placeholders(item) for item in obj]
    if isinstance(obj, dict):
        return {k: replace_placeholders(v) for k, v in obj.items()}
    return obj

rendered_data = replace_placeholders(data)
rendered_text = json.dumps(rendered_data, indent=2, ensure_ascii=False) + "\n"

json.loads(rendered_text)
if "__HOME_DIR__" in rendered_text or "__WORKSPACE_DIR__" in rendered_text:
    print("ERRO: placeholder nao substituido no settings.json gerado.", file=sys.stderr)
    sys.exit(1)

if target_path.exists():
    existing_text = target_path.read_text(encoding="utf-8")
    if existing_text == rendered_text:
        print(f"OK: {target_path} ja estava atualizado (sem alteracoes).")
        sys.exit(0)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = target_path.with_name(f"{target_path.name}.bak.{stamp}")
    shutil.copy2(target_path, backup_path)
    os.chmod(backup_path, 0o600)
    print(f"Backup criado: {backup_path}")

fd, tmp_name = tempfile.mkstemp(dir=str(target_path.parent), prefix=".settings.", suffix=".tmp")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
        tmp_file.write(rendered_text)
    os.chmod(tmp_name, 0o600)
    os.replace(tmp_name, target_path)
except Exception:
    if os.path.exists(tmp_name):
        os.unlink(tmp_name)
    raise

print(f"OK: {target_path} restaurado para workspace {workspace_dir}.")
PY
