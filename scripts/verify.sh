python3 - <<'PY'
from pathlib import Path

p = Path("scripts/verify.sh")
text = p.read_text(encoding="utf-8")

old_req = '  ".agents/hooks.json"\n)'
new_req = '  ".agents/hooks.json"\n  "scripts/bootstrap-agy.sh"\n)'
if '"scripts/bootstrap-agy.sh"' not in text:
    if old_req not in text:
        raise SystemExit("ERRO: bloco REQUIRED_FILES diferente do esperado; edite manualmente.")
    text = text.replace(old_req, new_req, 1)

old_py = "    pytest -q || return 1"
new_py = "    PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider || return 1"
if new_py not in text:
    if old_py not in text:
        raise SystemExit("ERRO: linha pytest -q diferente do esperado; edite manualmente.")
    text = text.replace(old_py, new_py, 1)

p.write_text(text, encoding="utf-8")
print("OK: scripts/verify.sh atualizado.")
PY

cat <<'EOF' > README.md
# [Nome do Projeto] (baseado em lab-harness)

## Ao criar um repositorio a partir deste template
1. Restaurar regras globais do `agy`: `bash scripts/bootstrap-agy.sh`
2. (Opcional) Deixe `PROJECT_STACK=""` em `scripts/verify.sh` para autodetectar testes Python (`pytest`/`unittest`) e `scripts/verify.stack.sh`, ou defina `python`, `node` ou `custom` e ajuste `REQUIRED_FILES`
3. Preencher os blocos `[PREENCHER]` em `AGENTS.md` (e adicionar `docs/` conforme a app crescer)
4. (Opcional) Dentro do `agy`, rode `/skills reload` e `/setup-matt-pocock-skills` para configurar tracker e docs de dominio neste repositorio
5. Validar o harness: `./scripts/verify.sh` e confirmar `/hooks` + `/permissions` no `agy`
EOF

bash -n scripts/verify.sh
git --no-pager diff scripts/verify.sh README.md
