# [Nome do Projeto] (baseado em lab-harness)

## Ao criar um repositorio a partir deste template
1. Restaurar regras globais do `agy`: `bash scripts/bootstrap-agy.sh`
2. Definir `PROJECT_STACK` (`python`, `node` ou `custom`) e `REQUIRED_FILES` em `scripts/verify.sh`
3. Preencher os blocos `[PREENCHER]` em `AGENTS.md` (e adicionar `docs/` conforme a app crescer)
4. Validar o harness: `./scripts/verify.sh` e confirmar `/hooks` + `/permissions` no `agy`