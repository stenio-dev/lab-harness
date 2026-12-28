#!/usr/bin/env bash
set -euo pipefail

# ==========================================================
# PARAMETROS DO PROJETO (ajuste ao criar um repo novo)
# ==========================================================
# No template, deixe vazio. Nos projetos: python | node | custom
PROJECT_STACK="${PROJECT_STACK:-}"

# Inclua aqui arquivos extras obrigatorios (ex.: "README.md" "pyproject.toml")
REQUIRED_FILES=(
  "AGENTS.md"
  ".devcontainer/devcontainer.json"
  ".agents/hooks.json"
)
# ==========================================================

echo "[1/4] Validando arquivos JSON..."
while IFS= read -r -d '' f; do
  if ! err="$(python3 -m json.tool "$f" 2>&1 >/dev/null)"; then
    echo "  ERRO JSON em $f:"
    echo "$err"
    exit 1
  fi
  echo "  OK: $f"
done < <(find . -name '*.json' -not -path './.git/*' -not -path './node_modules/*' -not -path './.venv/*' -print0)

echo "[2/4] Verificando arquivos sensiveis rastreados no Git..."
if git ls-files | grep -E '(^|/)\.env($|\.)|\.git-credentials|oauth-token|id_rsa|id_ed25519|\.pem$|\.key$|(^|/)settings\.json$' | grep -vE '(^|/)\.env\.(example|template)$'; then
  echo "  ERRO: possivel arquivo sensivel rastreado no Git."
  exit 1
fi
echo "  OK: nenhum arquivo sensivel rastreado."

echo "[3/4] Checando arquivos obrigatorios..."
for req in "${REQUIRED_FILES[@]}"; do
  if [ ! -s "$req" ]; then
    echo "  ERRO: arquivo ausente ou vazio: $req"
    exit 1
  fi
  echo "  OK: $req"
done

echo "[4/4] Checando stack do projeto..."
case "$PROJECT_STACK" in
  "")
    echo "  SKIP: nenhuma stack configurada (modo template)."
    ;;
  python)
    if command -v ruff >/dev/null; then
      ruff check .
    else
      echo "  WARN: ruff nao instalado."
    fi
    if command -v pytest >/dev/null; then
      pytest -q
    else
      echo "  ERRO: pytest nao encontrado."
      exit 1
    fi
    ;;
  node)
    npm run --if-present lint
    npm run --if-present typecheck
    npm test
    ;;
  custom)
    if [ -x "./scripts/verify.stack.sh" ]; then
      ./scripts/verify.stack.sh
    else
      echo "  ERRO: PROJECT_STACK=custom exige ./scripts/verify.stack.sh executavel."
      exit 1
    fi
    ;;
  *)
    echo "  ERRO: PROJECT_STACK invalido: $PROJECT_STACK"
    exit 1
    ;;
esac

echo "VERIFICACAO CONCLUIDA: OK"