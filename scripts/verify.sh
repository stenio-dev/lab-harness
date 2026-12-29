#!/usr/bin/env bash
set -euo pipefail

# ==========================================================
# PARAMETROS DO PROJETO (ajuste se quiser forcar uma stack)
# ==========================================================
# Vazio = auto-detecta verify.stack.sh e testes Python (pytest ou unittest).
# Valores explicitos: python | node | custom
PROJECT_STACK="${PROJECT_STACK:-}"

# Inclua aqui arquivos extras obrigatorios (ex.: "README.md" "pyproject.toml")
REQUIRED_FILES=(
  "AGENTS.md"
  ".devcontainer/devcontainer.json"
  ".agents/hooks.json"
  "scripts/bootstrap-agy.sh"
)
# ==========================================================

run_python_checks() {
  local require_tests="$1"
  local test_files=()
  local test_dirs=()
  local -A seen_dirs=()
  local f d

  mapfile -d '' -t test_files < <(
    find . -type f \( -name 'test_*.py' -o -name '*_test.py' \) \
      -not -path './.git/*' \
      -not -path './.venv/*' \
      -not -path './venv/*' \
      -not -path './node_modules/*' \
      -not -path '*/__pycache__/*' \
      -print0 | sort -z
  )

  if [ "${#test_files[@]}" -eq 0 ]; then
    if [ "$require_tests" = "yes" ]; then
      echo "  ERRO: nenhum arquivo de teste Python (test_*.py ou *_test.py) encontrado."
      return 1
    fi
    return 2
  fi

  if command -v ruff >/dev/null 2>&1; then
    echo "  Rodando ruff..."
    ruff check . || return 1
  fi

  if command -v pytest >/dev/null 2>&1; then
    echo "  Rodando pytest..."
    PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider || return 1
    return 0
  fi

  for f in "${test_files[@]}"; do
    d="${f%/*}"
    [ -z "$d" ] && d="."
    if [ -z "${seen_dirs[$d]+x}" ]; then
      seen_dirs["$d"]=1
      test_dirs+=("$d")
    fi
  done

  for d in "${test_dirs[@]}"; do
    if compgen -G "$d/test_*.py" >/dev/null; then
      echo "  Rodando unittest em $d (test_*.py)..."
      python3 -B -m unittest discover -s "$d" -p 'test_*.py' || return 1
    fi
    if compgen -G "$d/*_test.py" >/dev/null; then
      echo "  Rodando unittest em $d (*_test.py)..."
      python3 -B -m unittest discover -s "$d" -p '*_test.py' || return 1
    fi
  done

  return 0
}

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
    ran_any=0
    if [ -x "./scripts/verify.stack.sh" ]; then
      echo "  Rodando scripts/verify.stack.sh..."
      ./scripts/verify.stack.sh
      ran_any=1
    fi
    py_rc=0
    run_python_checks "no" || py_rc=$?
    if [ "$py_rc" -eq 1 ]; then
      exit 1
    elif [ "$py_rc" -eq 0 ]; then
      ran_any=1
    fi
    if [ "$ran_any" -eq 0 ]; then
      echo "  SKIP: nenhum teste de stack detectado (modo template)."
    fi
    ;;
  python)
    run_python_checks "yes"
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