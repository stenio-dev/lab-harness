(() => {
  "use strict";

  const state = {
    activeTab: "status",
    verifyRunning: false,
    verifyOutput: "",
    selectedDocPath: "",
    selectedDocContent: "",
    themeMode: "auto",
  };

  const els = {
    headerBranch: document.getElementById("header-branch"),
    btnTheme: document.getElementById("btn-theme"),
    themeLabel: document.getElementById("theme-label"),
    btnRefresh: document.getElementById("btn-refresh"),
    liveAnnouncer: document.getElementById("live-announcer"),

    statusBranchBadge: document.getElementById("status-branch-badge"),
    statusState: document.getElementById("status-state"),
    statusContent: document.getElementById("status-content"),
    gitStatusOutput: document.getElementById("git-status-output"),
    commitsList: document.getElementById("commits-list"),
    appsList: document.getElementById("apps-list"),

    verifyBadge: document.getElementById("verify-badge"),
    btnRunVerify: document.getElementById("btn-run-verify"),
    btnCopyVerify: document.getElementById("btn-copy-verify"),
    btnWrapVerify: document.getElementById("btn-wrap-verify"),
    verifyMeta: document.getElementById("verify-meta"),
    verifyWarning: document.getElementById("verify-warning"),
    verifyOutput: document.getElementById("verify-output"),

    docsCountBadge: document.getElementById("docs-count-badge"),
    docsListState: document.getElementById("docs-list-state"),
    docsList: document.getElementById("docs-list"),
    docCurrentPath: document.getElementById("doc-current-path"),
    btnCopyDoc: document.getElementById("btn-copy-doc"),
    btnWrapDoc: document.getElementById("btn-wrap-doc"),
    docReadState: document.getElementById("doc-read-state"),
    docContent: document.getElementById("doc-content"),

    skillsCountBadge: document.getElementById("skills-count-badge"),
    skillsState: document.getElementById("skills-state"),
    skillsList: document.getElementById("skills-list"),

    tabs: Array.from(document.querySelectorAll(".nav-tab")),
    panels: Array.from(document.querySelectorAll(".panel-card")),
  };

  function announce(message) {
    els.liveAnnouncer.textContent = "";
    window.requestAnimationFrame(() => {
      els.liveAnnouncer.textContent = message;
    });
  }

  function formatBytes(size) {
    if (typeof size !== "number" || Number.isNaN(size)) return "";
    if (size < 1024) return `${size} B`;
    return `${(size / 1024).toFixed(1)} KB`;
  }

  function setBadge(el, text, variant) {
    el.textContent = text;
    el.className = "badge";
    if (variant === "ok") el.classList.add("badge-ok");
    else if (variant === "warn") el.classList.add("badge-warn");
    else if (variant === "err") el.classList.add("badge-err");
  }

  function renderErrorBox(container, message, onRetry) {
    container.hidden = false;
    container.className = "state-box is-error";
    container.textContent = "";
    const msgEl = document.createElement("span");
    msgEl.textContent = message;
    container.appendChild(msgEl);

    if (typeof onRetry === "function") {
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "btn btn-secondary btn-compact";
      retryBtn.textContent = "Tentar novamente";
      retryBtn.addEventListener("click", onRetry);
      container.appendChild(retryBtn);
    }
  }

  async function copyText(text, buttonEl, defaultLabel) {
    if (!text) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const helper = document.createElement("textarea");
        helper.value = text;
        helper.setAttribute("readonly", "");
        helper.style.position = "fixed";
        helper.style.opacity = "0";
        document.body.appendChild(helper);
        helper.select();
        document.execCommand("copy");
        document.body.removeChild(helper);
      }
      buttonEl.textContent = "Copiado!";
      announce("Texto copiado para a area de transferencia.");
      window.setTimeout(() => {
        buttonEl.textContent = defaultLabel;
      }, 1800);
    } catch {
      buttonEl.textContent = "Falha ao copiar";
      window.setTimeout(() => {
        buttonEl.textContent = defaultLabel;
      }, 2000);
    }
  }

  function setActiveTab(tabName) {
    state.activeTab = tabName;
    for (const tab of els.tabs) {
      const active = tab.dataset.tab === tabName;
      tab.classList.toggle("is-active", active);
      if (active) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    for (const panel of els.panels) {
      panel.classList.toggle("is-active", panel.dataset.panel === tabName);
    }
  }

  function applyTheme(mode) {
    state.themeMode = mode;
    const root = document.documentElement;
    if (mode === "light" || mode === "dark") {
      root.setAttribute("data-theme", mode);
    } else {
      root.removeAttribute("data-theme");
    }
    const labels = { auto: "Auto", light: "Claro", dark: "Escuro" };
    els.themeLabel.textContent = labels[mode] || "Auto";
    try {
      window.localStorage.setItem("harness-ui-theme", mode);
    } catch {
      // ignore storage errors in private mode
    }
  }

  function initTheme() {
    let saved = "auto";
    try {
      const value = window.localStorage.getItem("harness-ui-theme");
      if (value === "light" || value === "dark" || value === "auto") {
        saved = value;
      }
    } catch {
      // ignore storage errors
    }
    applyTheme(saved);
  }

  async function fetchJson(url, options) {
    const response = await fetch(url, options);
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    return { response, data };
  }

  function renderSkills(skills) {
    els.skillsCountBadge.textContent = String(skills.length);
    els.skillsList.textContent = "";

    if (!skills.length) {
      els.skillsList.hidden = true;
      els.skillsState.hidden = false;
      els.skillsState.className = "state-box";
      els.skillsState.textContent = "Nenhuma skill encontrada em .agents/skills/.";
      return;
    }

    els.skillsState.hidden = true;
    els.skillsList.hidden = false;

    for (const skill of skills) {
      const li = document.createElement("li");
      li.className = "skill-card";

      const top = document.createElement("div");
      top.className = "skill-top";

      const nameEl = document.createElement("span");
      nameEl.className = "skill-name";
      nameEl.textContent = skill.name || "sem-nome";

      const badge = document.createElement("span");
      badge.className = skill.manual_only ? "badge badge-warn" : "badge badge-ok";
      badge.textContent = skill.manual_only ? "/manual" : "auto";

      top.appendChild(nameEl);
      top.appendChild(badge);

      const desc = document.createElement("p");
      desc.className = "skill-desc";
      desc.textContent = skill.description || "Sem descricao.";

      li.appendChild(top);
      li.appendChild(desc);
      els.skillsList.appendChild(li);
    }
  }

  async function loadStatus() {
    els.statusState.hidden = false;
    els.statusState.className = "state-box";
    els.statusState.textContent = "Carregando status do repositorio…";
    els.statusContent.hidden = true;

    els.skillsState.hidden = false;
    els.skillsState.className = "state-box";
    els.skillsState.textContent = "Carregando skills do workspace…";
    els.skillsList.hidden = true;

    try {
      const { response, data } = await fetchJson("/api/status");
      if (!response.ok || !data) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }

      const branch = data.branch || "desconhecida";
      els.headerBranch.textContent = branch;
      setBadge(els.statusBranchBadge, branch, "ok");

      els.gitStatusOutput.textContent =
        data.git_status || "(working tree limpo)";

      els.commitsList.textContent = "";
      const commits = Array.isArray(data.commits) ? data.commits : [];
      if (!commits.length) {
        const emptyLi = document.createElement("li");
        emptyLi.className = "state-box";
        emptyLi.textContent = "Nenhum commit encontrado.";
        els.commitsList.appendChild(emptyLi);
      } else {
        for (const commit of commits) {
          const li = document.createElement("li");
          li.className = "commit-item";

          const hash = document.createElement("span");
          hash.className = "commit-hash";
          hash.textContent = commit.hash || "";

          const msg = document.createElement("span");
          msg.className = "commit-msg";
          msg.textContent = commit.message || commit.line || "";

          li.appendChild(hash);
          li.appendChild(msg);
          els.commitsList.appendChild(li);
        }
      }

      els.appsList.textContent = "";
      const apps = Array.isArray(data.apps) ? data.apps : [];
      if (!apps.length) {
        const emptyChip = document.createElement("span");
        emptyChip.className = "state-box";
        emptyChip.textContent = "Nenhum app encontrado em apps/.";
        els.appsList.appendChild(emptyChip);
      } else {
        for (const appName of apps) {
          const chip = document.createElement("span");
          chip.className = "chip";
          chip.textContent = appName;
          els.appsList.appendChild(chip);
        }
      }

      els.statusState.hidden = true;
      els.statusContent.hidden = false;

      renderSkills(Array.isArray(data.skills) ? data.skills : []);
    } catch (err) {
      const msg = `Erro ao carregar status: ${err.message}`;
      els.headerBranch.textContent = "erro";
      setBadge(els.statusBranchBadge, "erro", "err");
      renderErrorBox(els.statusState, msg, loadStatus);
      renderErrorBox(els.skillsState, msg, loadStatus);
    }
  }

  async function loadDocContent(docPath) {
    state.selectedDocPath = docPath;
    state.selectedDocContent = "";
    els.btnCopyDoc.disabled = true;
    els.docCurrentPath.textContent = docPath;

    for (const btn of els.docsList.querySelectorAll(".doc-item")) {
      btn.setAttribute(
        "aria-selected",
        btn.dataset.path === docPath ? "true" : "false"
      );
    }

    els.docReadState.hidden = false;
    els.docReadState.className = "state-box";
    els.docReadState.textContent = `Carregando ${docPath}…`;

    try {
      const query = encodeURIComponent(docPath);
      const { response, data } = await fetchJson(`/api/doc?path=${query}`);
      if (!response.ok || !data) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }

      state.selectedDocContent = data.content || "";
      els.docReadState.hidden = true;
      els.docContent.textContent = state.selectedDocContent || "(arquivo vazio)";
      els.btnCopyDoc.disabled = !state.selectedDocContent;
    } catch (err) {
      renderErrorBox(
        els.docReadState,
        `Erro ao ler ${docPath}: ${err.message}`,
        () => loadDocContent(docPath)
      );
      els.docContent.textContent = "";
    }
  }

  async function loadDocs() {
    els.docsListState.hidden = false;
    els.docsListState.className = "state-box";
    els.docsListState.textContent = "Carregando lista de documentos…";
    els.docsList.hidden = true;

    try {
      const { response, data } = await fetchJson("/api/docs");
      if (!response.ok || !data) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }

      const docs = Array.isArray(data.docs) ? data.docs : [];
      els.docsCountBadge.textContent = String(docs.length);
      els.docsList.textContent = "";

      if (!docs.length) {
        els.docsListState.textContent = "Nenhum documento permitido encontrado.";
        return;
      }

      els.docsListState.hidden = true;
      els.docsList.hidden = false;

      for (const doc of docs) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "doc-item";
        btn.setAttribute("role", "option");
        btn.dataset.path = doc.path;
        btn.setAttribute(
          "aria-selected",
          doc.path === state.selectedDocPath ? "true" : "false"
        );

        const pathSpan = document.createElement("span");
        pathSpan.className = "doc-item-path";
        pathSpan.textContent = doc.path;

        const metaSpan = document.createElement("span");
        metaSpan.className = "doc-item-meta";
        metaSpan.textContent = formatBytes(doc.size);

        btn.appendChild(pathSpan);
        btn.appendChild(metaSpan);
        btn.addEventListener("click", () => loadDocContent(doc.path));
        els.docsList.appendChild(btn);
      }

      const stillExists = docs.some((d) => d.path === state.selectedDocPath);
      if (stillExists) {
        loadDocContent(state.selectedDocPath);
      } else if (!state.selectedDocPath && docs.length > 0) {
        loadDocContent(docs[0].path);
      }
    } catch (err) {
      renderErrorBox(
        els.docsListState,
        `Erro ao listar documentos: ${err.message}`,
        loadDocs
      );
    }
  }

  async function runVerify() {
    if (state.verifyRunning) return;
    state.verifyRunning = true;
    els.btnRunVerify.disabled = true;
    els.btnRunVerify.setAttribute("aria-busy", "true");
    els.btnCopyVerify.disabled = true;
    els.verifyWarning.hidden = true;

    setBadge(els.verifyBadge, "Rodando…", "warn");
    els.verifyMeta.textContent = "Executando ./scripts/verify.sh…";
    els.verifyOutput.textContent = "Aguardando saida de ./scripts/verify.sh…";
    announce("Verificacao iniciada.");

    try {
      const { response, data } = await fetchJson("/api/verify", {
        method: "POST",
        headers: {
          "X-Harness-UI": "1",
        },
      });

      if (response.status === 409) {
        setBadge(els.verifyBadge, "Em uso", "warn");
        els.verifyMeta.textContent =
          (data && data.error) || "Ja existe uma verificacao em andamento.";
        return;
      }

      if (!response.ok || !data) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }

      state.verifyOutput = data.output || "";
      els.verifyOutput.textContent = state.verifyOutput || "(sem saida)";
      els.btnCopyVerify.disabled = !state.verifyOutput;

      const durationText =
        typeof data.duration_s === "number" ? `${data.duration_s.toFixed(2)}s` : "?";
      els.verifyMeta.textContent = `Exit code: ${data.exit_code} · Duracao: ${durationText}`;

      if (data.timed_out) {
        setBadge(els.verifyBadge, "Timeout", "err");
        announce("Verificacao expirou por timeout.");
      } else if (data.ok) {
        setBadge(els.verifyBadge, "OK (0)", "ok");
        announce("Verificacao concluida com sucesso.");
      } else {
        setBadge(els.verifyBadge, `Erro (${data.exit_code})`, "err");
        announce(`Verificacao falhou com codigo ${data.exit_code}.`);
      }

      if (data.truncated) {
        els.verifyWarning.hidden = false;
        els.verifyWarning.textContent =
          "A saida excedeu o limite seguro e foi truncada no servidor.";
      }
    } catch (err) {
      setBadge(els.verifyBadge, "Falha", "err");
      els.verifyMeta.textContent = `Erro ao chamar /api/verify: ${err.message}`;
      els.verifyOutput.textContent = `Nao foi possivel executar ./scripts/verify.sh.\nDetalhes: ${err.message}`;
      announce("Falha ao executar verificacao.");
    } finally {
      state.verifyRunning = false;
      els.btnRunVerify.disabled = false;
      els.btnRunVerify.removeAttribute("aria-busy");
    }
  }

  function setupWrapToggle(buttonEl, preEl) {
    buttonEl.addEventListener("click", () => {
      const wrapped = preEl.classList.toggle("is-wrapped");
      buttonEl.setAttribute("aria-pressed", wrapped ? "true" : "false");
    });
  }

  function bindEvents() {
    for (const tab of els.tabs) {
      tab.addEventListener("click", () => {
        setActiveTab(tab.dataset.tab);
      });
    }

    els.btnTheme.addEventListener("click", () => {
      const next =
        state.themeMode === "auto"
          ? "dark"
          : state.themeMode === "dark"
          ? "light"
          : "auto";
      applyTheme(next);
    });

    els.btnRefresh.addEventListener("click", () => {
      loadStatus();
      loadDocs();
      announce("Atualizando dados do painel.");
    });

    els.btnRunVerify.addEventListener("click", runVerify);
    els.btnCopyVerify.addEventListener("click", () =>
      copyText(state.verifyOutput, els.btnCopyVerify, "Copiar saida")
    );
    els.btnCopyDoc.addEventListener("click", () =>
      copyText(state.selectedDocContent, els.btnCopyDoc, "Copiar")
    );

    setupWrapToggle(els.btnWrapVerify, els.verifyOutput);
    setupWrapToggle(els.btnWrapDoc, els.docContent);
  }

  initTheme();
  bindEvents();
  setActiveTab("status");
  loadStatus();
  loadDocs();
})();
