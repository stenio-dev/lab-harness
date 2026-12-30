# Painel Operacional (`panel/`)

MVP mobile-first (sem dependencias externas nem CDN) para acompanhar o estado do
repositorio `lab-harness`, ler documentos permitidos, listar skills do workspace
e disparar `./scripts/verify.sh` pelo navegador (desktop ou celular).

## Como iniciar

Na raiz do repositorio:

```bash
python3 -B panel/server.py
```

O servidor sobe por padrao em `http://127.0.0.1:8000`. Voce pode alterar o bind
com `--host` e `--port`:

```bash
python3 -B panel/server.py --host 127.0.0.1 --port 8000
```

> Use `python3 -B` para evitar gravar `__pycache__` no workspace.

## Seguranca no GitHub Codespaces

- Na aba **Portas (Ports)** do Codespaces, mantenha a porta **`8000`** sempre
  como **`Private`** (nunca altere para `Public`).
- Com a porta `Private`, apenas sua conta GitHub autenticada consegue abrir o
  endereco encaminhado.
- Protecoes ativas no backend (`panel/server.py`):
  - `GET /api/docs` e `GET /api/doc?path=...` usam allowlist estrita (`.md` e
    `.json` em `AGENTS.md`, `README.md`, `GLOSSARY.md`, `panel/README.md` e
    `docs/**`), com `Path.resolve()` + `is_relative_to(REPO_ROOT)` e bloqueio
    explicito de `.git`, `.env`, chaves/credenciais e `settings.json` fora do
    template (`docs/agy-settings.template.json`).
  - `POST /api/verify` executa apenas `["./scripts/verify.sh"]` com
    `shell=False`, timeout de 60s, lock contra concorrencia (`409 Conflict`),
    truncamento de saida gigante e protecao basica contra CSRF (header
    obrigatorio `X-Harness-UI: 1` e validacao de `Origin` quando presente).

## Como testar no celular

1. Inicie o servidor no Codespace com `python3 -B panel/server.py`.
2. Na aba **Portas** do Codespaces, confirme que a porta `8000` esta com
   visibilidade **`Private`** e copie a URL encaminhada
   (`https://<seu-codespace>-8000.app.github.dev`).
3. Abra essa URL no navegador do celular (faca login no GitHub se solicitado).
4. Opcional: use **Adicionar a tela inicial** no navegador mobile — o painel
   inclui `/manifest.json` valido para abrir como atalho em modo standalone.
5. No celular, navegue pela barra inferior fixa (**Status**, **Verify**,
   **Docs**, **Skills**); no desktop (`>= 900px`), os quatro paineis aparecem
   simultaneamente em grade de 2 colunas.

## Endpoints disponiveis

- `GET /` — Interface web mobile-first (`panel/static/`)
- `GET /api/status` — Branch atual, `git status -sb`, ultimos 5 commits, apps em
  `apps/` e skills em `.agents/skills/`
- `GET /api/docs` — Lista documentos permitidos
- `GET /api/doc?path=...` — Le o conteudo de um documento permitido
- `POST /api/verify` — Executa `./scripts/verify.sh` (requer `X-Harness-UI: 1`)
