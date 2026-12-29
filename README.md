# [Nome do Projeto] (baseado em lab-harness)

## Ao criar um repositorio a partir deste template
1. Restaurar regras globais do `agy`: `bash scripts/bootstrap-agy.sh`
2. (Opcional) Deixe `PROJECT_STACK=""` em `scripts/verify.sh` para autodetectar testes Python (`pytest`/`unittest`) e `scripts/verify.stack.sh`, ou defina `python`, `node` ou `custom` e ajuste `REQUIRED_FILES`
3. Preencher os blocos `[PREENCHER]` em `AGENTS.md` (e adicionar `docs/` conforme a app crescer)
4. (Opcional) Dentro do `agy`, rode `/skills reload` e `/setup-matt-pocock-skills` para configurar tracker e docs de dominio neste repositorio
5. Validar o harness: `./scripts/verify.sh` e confirmar `/hooks` + `/permissions` no `agy`
