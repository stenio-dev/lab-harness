#!/usr/bin/env bash
set -euo pipefail

echo "[1/3] Validando arquivos JSON..."
while IFS= read -r -d '' f; do
  python3 -m json.tool "$f" > /dev/null
  echo "  OK: $f"
done < <(find . -name '*.json' -not -path './.git/*' -not -path './node_modules/*' -print0)

echo "[2/3] Verificando arquivos sensiveis rastreados no Git..."
if git ls-files | grep -E '(^|/)\.env($|\.)|\.git-credentials|oauth-token|id_rsa|id_ed25519|\.pem$|\.key$'; then
  echo "  ERRO: possivel arquivo sensivel rastreado no Git."
  exit 1
fi
echo "  OK: nenhum arquivo sensivel rastreado."

echo "[3/3] Checando arquivos obrigatorios do harness..."
for req in AGENTS.md .devcontainer/devcontainer.json; do
  if [ ! -s "$req" ]; then
    echo "  ERRO: arquivo ausente ou vazio: $req"
    exit 1
  fi
  echo "  OK: $req"
done

echo "VERIFICACAO CONCLUIDA: OK"
