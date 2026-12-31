# Lista de Tarefas (`teste-tarefas`)

Aplicação web simples e autocontida de lista de tarefas feita apenas com HTML, CSS e JavaScript puro, sem dependências externas.

## Funcionalidades

- Adicionar, editar, concluir e excluir tarefas.
- Filtrar por **Todas**, **Pendentes** e **Concluídas**, com contadores em tempo real.
- Limpar todas as tarefas concluídas de uma vez.
- Persistência automática no navegador via `localStorage`.
- Tema claro/escuro com detecção automática do sistema e alternância manual.

## Arquivos

- `index.html`: estrutura semântica e acessível (usa apenas caminhos relativos `./styles.css` e `./app.js`, compatível com `/teste-tarefas/`).
- `styles.css`: layout responsivo *mobile-first* com tokens de tema claro/escuro.
- `app.js`: estado da lista, filtros, edição inline e persistência em `localStorage`.

## Como executar localmente

A partir da pasta `apps/teste-tarefas/`:

```bash
python3 -m http.server 8080
```

Ou servindo a partir de `apps/` para testar no caminho `/teste-tarefas/`:

```bash
python3 -m http.server 8080 --directory apps
```

Depois acesse `http://localhost:8080/teste-tarefas/`.
