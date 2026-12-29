# AGENTS.md

## Projeto
- Nome: [PREENCHER: nome-do-projeto]
- Objetivo: [PREENCHER: 1-2 frases sobre o que a aplicacao faz]
- Fora de escopo: [PREENCHER: o que nao entra nesta versao]

## Stack e ambiente
- Linguagem/Runtime: [PREENCHER: ex. Python 3.12 / Node 22]
- Gerenciador: [PREENCHER: ex. uv / pip / npm]
- Servicos/Portas: [PREENCHER: ex. nenhum / API :8000]

## Comandos canonicos
- Instalar: [PREENCHER]
- Rodar local: [PREENCHER]
- Verificacao completa: `./scripts/verify.sh`
- Lint / Typecheck / Testes: [PREENCHER ou apontar para PROJECT_STACK em scripts/verify.sh]

## Mapa do repositorio
- `src/` ou `app/`: [PREENCHER]
- `tests/`: [PREENCHER]
- `docs/`: especificacoes e decisoes (ADRs)
- `scripts/`: `verify.sh`, `bootstrap-agy.sh` e hooks do harness

## Guardrails e convencoes
- Nao alterar `.devcontainer/`, `.agents/hooks.json`, `scripts/hook_*.py` nem `settings.json` sem aprovacao explicita.
- Nunca versionar `.env`, credenciais ou tokens; usar `.env.example` para documentar variaveis.
- Nao instalar dependencias globais nem rodar comandos destrutivos (`rm -rf`, `sudo`, `git push --force`).
- Propor plano curto antes de refatoracoes grandes ou mudancas de arquitetura.

## Definicao de pronto (DoD)
- `./scripts/verify.sh` termina com `VERIFICACAO CONCLUIDA: OK`.
- Testes novos cobrem o comportamento alterado (incluindo casos de borda).
- `README.md` e `docs/` atualizados quando mudam comandos, endpoints, variaveis de ambiente ou arquitetura.
- Revisar `git diff` e aguardar aprovacao antes de `git commit` ou `git push`.

## Agent skills

### Issue tracker

Issues and specs are tracked as local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` and `docs/adr/` at the repo root). See `docs/agents/domain.md`.
