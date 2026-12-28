# Regras do Repositório (lab-harness)

## Objetivo
Laboratório para configurar e testar um ambiente com agent harness usando Antigravity CLI (`agy`) no GitHub Codespaces.

## Estrutura
- `.devcontainer/devcontainer.json`: setup reprodutível do container.
- `docs/`: decisões técnicas, especificações e notas do laboratório.

## Fluxo de Trabalho do Agente
1. Antes de editar arquivos, resuma o plano de alteração e liste quais arquivos serão tocados.
2. Faça mudanças pequenas, focadas e fáceis de reverter.
3. Não execute comandos destrutivos (`rm -rf`, `git reset --hard`, `git push --force`) sem confirmação explícita.
4. Ao concluir uma tarefa, informe o que mudou e como verificar o resultado.

## Segurança e Escopo
- Nunca grave tokens, chaves de API ou credenciais em arquivos versionados.
- Trabalhe apenas dentro de `/workspaces/lab-harness`.
- Não altere `.devcontainer/` sem pedido explícito.