# Painel Operacional e Fabrica Conversacional (`panel/`)

Interface web mobile-first (Python stdlib + HTML/CSS/JS puro, sem CDN nem
build Node) para operar o repositorio `lab-harness` pelo desktop ou celular:
- **Fabrica**: chat central conectado ao binario oficial `agy` via SSE com
  **Orbita reativa** de skills, ferramentas e subagentes em tempo real.
- **Status**: branch atual, `git status -sb`, ultimos 5 commits, apps e skills.
- **Docs**: leitor de documentos permitidos (`.md` e `.json`).
- **Verify**: disparo e visualizacao de `./scripts/verify.sh`.

## Como iniciar

Na raiz do repositorio:

```bash
python3 -B panel/server.py
```

O servidor sobe por padrao em `http://127.0.0.1:8000` junto com um servidor
estatico de preview isolado (read-only) para apps gerados em `apps/<slug>/` na
porta `127.0.0.1:8080`. Voce pode ajustar com `--host`, `--port`,
`--preview-port` ou `HARNESS_PREVIEW_PORT`:

```bash
python3 -B panel/server.py --host 127.0.0.1 --port 8000 --preview-port 8080
```

> Use `--preview-port -1` (ou `HARNESS_PREVIEW_PORT=off`) para desativar o
> servidor de preview. Se a porta de preview ja estiver ocupada, o painel
> principal sobe normalmente com `preview_enabled: false`.
> Use `python3 -B` para evitar gravar `__pycache__` no workspace.

### Testando sem gastar cota real (simulador NDJSON)

Para exercitar a UI e a orbita localmente sem chamar o modelo real, injete o
simulador de testes via variavel de ambiente local:

```bash
HARNESS_AGY_CMD="python3 -B panel/tests/fake_agy.py" python3 -B panel/server.py
```

## Protocolo real do `agy` (Fase 1)

A ponte (`panel/agent_bridge.py`) usa o contrato real observado no binario
`agy` instalado:

- **Execucao por turno**: `agy -p <mensagem> --output-format stream-json`
  (adicionando `--resume <conversation_id>` nos turnos seguintes da mesma
  conversa).
- **Por que subprocesso por turno com `--resume`?** Garante ciclo de vida limpo
  em cada turno, cancelamento deterministico (`terminate()` + fallback `kill()`)
  sem processos ociosos/zumbis e continuidade nativa de conversa via
  `conversation_id` confirmado no `agy`.
- **Eventos NDJSON consumidos**:
  - `event: "init"`: `conversation_id`, `init.tools`, `init.permission_mode` e
    `init.expanded_commands` (skills/comandos expandidos).
  - `event: "step_update"`: `step_update.step_type` (`user_input`,
    `system_message`, `agent_response` com `text_delta` e `usage`, `tool` com
    `tool_name`/`tool_info.parameters`/`state`, e `subagent` / `invoke_subagent`).
  - `event: "result"`: `status` (`SUCCESS`/`ERROR`/`CANCELLED`), `response`,
    `duration_seconds`, `num_turns` e `usage` (`input_tokens`, `output_tokens`,
    `thinking_tokens`, `cache_read_tokens`, `total_tokens`).
  - Linhas nao-JSON em `stdout`/`stderr` sao toleradas como diagnostico
    truncado/redigido sem derrubar o SSE.

## Seguranca no GitHub Codespaces

- Na aba **Portas (Ports)** do Codespaces, mantenha **ambas** as portas
  **`8000`** (painel/API) e **`8080`** (preview isolado de `apps/`) sempre como
  **`Private`** (nunca altere nenhuma delas para `Public`).
- Com as portas em `Private`, apenas sua conta GitHub autenticada consegue abrir
  as URLs encaminhadas (`https://<seu-codespace>-8000.app.github.dev` e
  `https://<seu-codespace>-8080.app.github.dev/<slug>/`).
- **Isolacao de origem do preview (`panel/preview_server.py`)**: apps estaticos
  gerados em `apps/` sao servidos em uma porta/origem separada da API da
  Fabrica, somente `GET`/`HEAD` (read-only), sem listagem de diretorios, com
  validacao estrita de slug, `Path.resolve()` + `is_relative_to(apps/)`,
  bloqueio de symlinks externos, dotfiles e arquivos sensiveis (`.env*`,
  `*.pem`, `*.key`, `*secret*`, `*credentials*`, `*.db`, `*.sqlite*`), e
  derivacao segura de URL (sem open redirect por `Host` arbitrario).
- **Nunca usa `--dangerously-skip-permissions`**: o `agy` roda sempre no modo
  de permissoes seguro do ambiente (ex.: `proceed-in-sandbox`), respeitando o
  sandbox de terminal e os hooks do workspace.
- Protecoes ativas no backend (`panel/server.py` e `panel/agent_bridge.py`):
  - **CSRF e `Origin`**: todos os `POST` (`/api/verify`, `/api/chat/send`,
    `/api/chat/stop`) exigem `X-Harness-UI: 1` e validam `Origin` contra
    `Host`/`X-Forwarded-Host`.
  - **Headers HTTP**: `X-Content-Type-Options: nosniff`,
    `Referrer-Policy: no-referrer` e `Content-Security-Policy` restritiva
    (`default-src 'self'`, `script-src 'self'`, sem `frame-ancestors 'none'`
    para preservar o preview embutido do Codespaces).
  - **Limites e concorrencia**: payload de chat limitado a 16 KB, validacao
    estrita de `conversation_id`, um turno por vez (`409 Conflict`), lock em
    `/api/verify` (`409 Conflict`) e redacao de caminhos/segredos sensiveis
    (`.env`, `.pem`, `.key`, tokens) nos resumos da orbita e mensagens de erro.
  - **Allowlist de Docs**: `GET /api/docs` e `GET /api/doc?path=...` usam
    allowlist estrita com `Path.resolve()` + `is_relative_to(REPO_ROOT)`.
  - **Frontend sem `innerHTML`**: Markdown do LLM e dados da API sao
    renderizados em DOM puro (`createElement` + `textContent`).

## Endpoints disponiveis

- `GET /` — Interface web mobile-first (`panel/static/`)
- `GET /manifest.json` — Manifesto PWA (`application/manifest+json`)
- `GET /icon.svg` — Icone vetorial leve (`image/svg+xml`)
- `GET /api/chat/state` — Snapshot atual da ponte (`status`, `agy_available`,
  `conversation_id`, `skills`, `orbit_nodes`, `history`)
- `POST /api/chat/send` — Inicia turno do `agy` (requer `X-Harness-UI: 1`,
  valida JSON `{ "message", "conversation_id"? }`, responde `202` ou `409`)
- `GET /api/chat/stream` — Stream SSE (`text/event-stream`) com eventos
  `session`, `text_delta`, `orbit`, `result`, `error`, heartbeat `: ping` (~15s)
  e replay via `Last-Event-ID`
- `POST /api/chat/stop` — Encerra o subprocesso do turno ativo (`terminate()` /
  `kill()`) e libera o lock (requer `X-Harness-UI: 1`)
- `GET /api/status` — Branch atual, `git status -sb`, ultimos 5 commits, apps e
  skills (inclui resumo de preview)
- `GET /api/apps` — Lista apps prontos em `apps/<slug>/` (com `index.html`),
  estado do servidor de preview (`preview_enabled`, `preview_port`) e URL
  segura derivada para a origem isolada de preview (`8080`)
- `GET /api/docs` — Lista documentos permitidos
- `GET /api/doc?path=...` — Le o conteudo de um documento permitido
- `POST /api/verify` — Executa `./scripts/verify.sh` (requer `X-Harness-UI: 1`)

## Como testar no celular

1. Inicie o servidor no Codespace com `python3 -B panel/server.py`.
2. Na aba **Portas** do Codespaces, confirme que a porta `8000` esta como
   **`Private`** e abra `https://<seu-codespace>-8000.app.github.dev`.
3. Opcional: use **Adicionar a tela inicial** no navegador mobile (o manifesto
   em `/manifest.json` e o icone `/icon.svg` habilitam modo standalone).
4. Na tela **Fabrica**, acompanhe o **Radar Orbital** no topo, toque em
   **Orbita (N)** para abrir o mapa completo + inspetor e use a barra inferior
   fixa para alternar entre **Fabrica**, **Status**, **Docs** e **Verify**.
