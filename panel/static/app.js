(() => {
  "use strict";

  const THEME_COLORS = {
    light: "#0f766e",
    dark: "#0b1120",
  };

  const state = {
    activeTab: "fabrica",
    themeMode: "auto",

    // Verify & Docs & Status
    verifyRunning: false,
    verifyOutput: "",
    selectedDocPath: "",
    selectedDocContent: "",

    // Apps preview
    previewEnabled: false,
    previewPort: null,
    previewNote: null,
    previewApps: [],
    previewAppsMap: new Map(), // slug -> { slug, url, url_reason, updated_at }
    statusAppSlugs: [],

    // Chat & Orbit
    bridgeStatus: "idle",
    agyAvailable: true,
    conversationId: null,
    activeRunId: null,
    lastEventId: 0,
    lastUserMessage: "",
    messages: [],
    workspaceSkills: [],
    orbitMap: new Map(), // id -> node
    selectedSatelliteId: null,
    eventSource: null,
    chatStatePromise: null,
    reconnectTimer: null,
    sheetOpen: false,
  };

  const els = {
    metaThemeColor: document.getElementById("meta-theme-color"),
    headerBranch: document.getElementById("header-branch"),
    btnTheme: document.getElementById("btn-theme"),
    themeLabel: document.getElementById("theme-label"),
    btnRefresh: document.getElementById("btn-refresh"),
    liveAnnouncer: document.getElementById("live-announcer"),

    // Fabrica / Chat
    mobileRadarPills: document.getElementById("mobile-radar-pills"),
    mobileOrbitCount: document.getElementById("mobile-orbit-count"),
    btnOpenOrbitSheet: document.getElementById("btn-open-orbit-sheet"),
    orbitSkillsCount: document.getElementById("orbit-skills-count"),
    orbitSkillsList: document.getElementById("orbit-skills-list"),
    orbitRuntimeCount: document.getElementById("orbit-runtime-count"),
    orbitRuntimeList: document.getElementById("orbit-runtime-list"),
    chatConvLabel: document.getElementById("chat-conv-label"),
    chatStatusBadge: document.getElementById("chat-status-badge"),
    btnNewChat: document.getElementById("btn-new-chat"),
    fabricaAppsBar: document.getElementById("fabrica-apps-bar"),
    fabricaAppsList: document.getElementById("fabrica-apps-list"),
    chatErrorBanner: document.getElementById("chat-error-banner"),
    chatErrorText: document.getElementById("chat-error-text"),
    btnChatReconnect: document.getElementById("btn-chat-reconnect"),
    btnChatRetry: document.getElementById("btn-chat-retry"),
    chatThread: document.getElementById("chat-thread"),
    chatEmpty: document.getElementById("chat-empty"),
    chatActivityBar: document.getElementById("chat-activity-bar"),
    chatActivityText: document.getElementById("chat-activity-text"),
    chatForm: document.getElementById("chat-form"),
    chatInput: document.getElementById("chat-input"),
    btnChatSend: document.getElementById("btn-chat-send"),
    btnChatStop: document.getElementById("btn-chat-stop"),

    // Desktop inspector
    desktopInspector: document.getElementById("desktop-inspector"),
    desktopInspectorName: document.getElementById("desktop-inspector-name"),
    desktopInspectorKind: document.getElementById("desktop-inspector-kind"),
    desktopInspectorMeta: document.getElementById("desktop-inspector-meta"),
    desktopInspectorDesc: document.getElementById("desktop-inspector-desc"),
    desktopInspectorLog: document.getElementById("desktop-inspector-log"),
    btnCloseDesktopInspector: document.getElementById("btn-close-desktop-inspector"),

    // Mobile sheet & inspector
    orbitSheetBackdrop: document.getElementById("orbit-sheet-backdrop"),
    orbitSheet: document.getElementById("orbit-sheet"),
    btnCloseOrbitSheet: document.getElementById("btn-close-orbit-sheet"),
    sheetRuntimeList: document.getElementById("sheet-runtime-list"),
    sheetSkillsList: document.getElementById("sheet-skills-list"),
    mobileInspector: document.getElementById("mobile-inspector"),
    mobileInspectorName: document.getElementById("mobile-inspector-name"),
    mobileInspectorKind: document.getElementById("mobile-inspector-kind"),
    mobileInspectorMeta: document.getElementById("mobile-inspector-meta"),
    mobileInspectorDesc: document.getElementById("mobile-inspector-desc"),
    mobileInspectorLog: document.getElementById("mobile-inspector-log"),
    btnCloseMobileInspector: document.getElementById("btn-close-mobile-inspector"),

    // Status
    statusBranchBadge: document.getElementById("status-branch-badge"),
    statusState: document.getElementById("status-state"),
    statusContent: document.getElementById("status-content"),
    gitStatusOutput: document.getElementById("git-status-output"),
    commitsList: document.getElementById("commits-list"),
    appsPreviewNotice: document.getElementById("apps-preview-notice"),
    appsList: document.getElementById("apps-list"),
    skillsCountBadge: document.getElementById("skills-count-badge"),
    skillsState: document.getElementById("skills-state"),
    skillsList: document.getElementById("skills-list"),

    // Verify
    verifyBadge: document.getElementById("verify-badge"),
    btnRunVerify: document.getElementById("btn-run-verify"),
    btnCopyVerify: document.getElementById("btn-copy-verify"),
    btnWrapVerify: document.getElementById("btn-wrap-verify"),
    verifyMeta: document.getElementById("verify-meta"),
    verifyWarning: document.getElementById("verify-warning"),
    verifyOutput: document.getElementById("verify-output"),

    // Docs
    docsCountBadge: document.getElementById("docs-count-badge"),
    docsListState: document.getElementById("docs-list-state"),
    docsList: document.getElementById("docs-list"),
    docCurrentPath: document.getElementById("doc-current-path"),
    btnCopyDoc: document.getElementById("btn-copy-doc"),
    btnWrapDoc: document.getElementById("btn-wrap-doc"),
    docReadState: document.getElementById("doc-read-state"),
    docContent: document.getElementById("doc-content"),

    // Nav
    navTabs: Array.from(document.querySelectorAll(".nav-tab, .desktop-tab")),
    views: Array.from(document.querySelectorAll(".view-section")),
    fillButtons: Array.from(document.querySelectorAll("[data-fill]")),
  };

  function announce(message) {
    if (!message) return;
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

  function formatTime(iso) {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      return d.toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    } catch {
      return "";
    }
  }

  function formatDuration(ms) {
    if (typeof ms !== "number" || Number.isNaN(ms)) return "";
    if (ms < 1000) return `${Math.round(ms)}ms`;
    return `${(ms / 1000).toFixed(1)}s`;
  }

  function setBadge(el, text, variant) {
    el.textContent = text;
    el.className = "badge";
    if (variant === "ok") el.classList.add("badge-ok");
    else if (variant === "warn") el.classList.add("badge-warn");
    else if (variant === "err") el.classList.add("badge-err");
    else if (variant === "subagent") el.classList.add("badge-subagent");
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
      announce("Texto copiado para a área de transferência.");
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

  /* ----------------------------------------------------------------------
   * Theme (Sistema / Claro / Escuro) + meta[name=theme-color]
   * -------------------------------------------------------------------- */
  const darkMedia =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-color-scheme: dark)")
      : null;

  function syncThemeColorMeta() {
    if (!els.metaThemeColor) return;
    let effective = state.themeMode;
    if (effective === "auto") {
      effective = darkMedia && darkMedia.matches ? "dark" : "light";
    }
    els.metaThemeColor.setAttribute(
      "content",
      effective === "dark" ? THEME_COLORS.dark : THEME_COLORS.light
    );
  }

  function applyTheme(mode) {
    state.themeMode = mode;
    const root = document.documentElement;
    if (mode === "light" || mode === "dark") {
      root.setAttribute("data-theme", mode);
    } else {
      root.removeAttribute("data-theme");
    }
    const labels = { auto: "Sistema", light: "Claro", dark: "Escuro" };
    els.themeLabel.textContent = labels[mode] || "Sistema";
    syncThemeColorMeta();
    try {
      window.localStorage.setItem("harness-ui-theme", mode);
    } catch {
      // ignore private storage restrictions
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
      // ignore
    }
    applyTheme(saved);
    if (darkMedia && typeof darkMedia.addEventListener === "function") {
      darkMedia.addEventListener("change", syncThemeColorMeta);
    }
  }

  /* ----------------------------------------------------------------------
   * Navigation
   * -------------------------------------------------------------------- */
  function syncChatAndStream(forceReconnect) {
    return loadChatState().then(() => connectStream(Boolean(forceReconnect)));
  }

  function setActiveTab(tabName, options) {
    const opts = options || {};
    state.activeTab = tabName;
    for (const tab of els.navTabs) {
      const active = tab.dataset.tab === tabName;
      tab.classList.toggle("is-active", active);
      if (active) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    for (const view of els.views) {
      view.classList.toggle("is-active", view.dataset.panel === tabName);
    }
    if (tabName === "fabrica" && opts.syncChat !== false) {
      const es = state.eventSource;
      if (!es || es.readyState === 2) {
        syncChatAndStream(false);
      }
    }
  }

  /* ----------------------------------------------------------------------
   * Safe pure-DOM Markdown renderer (createElement + textContent only)
   * -------------------------------------------------------------------- */
  function sanitizeHttpUrl(rawUrl) {
    try {
      const parsed = new URL(rawUrl, window.location.origin);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch {
      // invalid url
    }
    return null;
  }

  function extractAppsSlugFromFileUrl(rawFileUrl) {
    const match = String(rawFileUrl || "").match(
      /^file:\/\/\/.*?\/apps\/([A-Za-z0-9][A-Za-z0-9._-]{0,63})(?:[/?#]|$)/i
    );
    return match ? match[1] : null;
  }

  function appendFileAppReference(parent, label, rawFileUrl) {
    const slug = extractAppsSlugFromFileUrl(rawFileUrl);
    if (slug && state.previewAppsMap.has(slug)) {
      const appInfo = state.previewAppsMap.get(slug);
      const safePreview = appInfo && appInfo.url ? sanitizeHttpUrl(appInfo.url) : null;
      if (safePreview) {
        const link = document.createElement("a");
        link.className = "md-link";
        link.href = safePreview;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = `${label || `Abrir ${slug}`} ↗`;
        parent.appendChild(link);
        return;
      }
    }
    const codeEl = document.createElement("code");
    codeEl.className = "md-inline-code";
    codeEl.textContent = label || rawFileUrl;
    parent.appendChild(codeEl);
  }

  function appendInlineMarkdown(parent, text) {
    const tokenRe =
      /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|\[([^\]\n]+)\]\((file:\/\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()]+)|(file:\/\/\/[^\s<>()]+))/g;
    let lastIndex = 0;
    let match;

    while ((match = tokenRe.exec(text)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(
          document.createTextNode(text.slice(lastIndex, match.index))
        );
      }

      const full = match[0];
      if (full.startsWith("`") && full.endsWith("`")) {
        const codeEl = document.createElement("code");
        codeEl.className = "md-inline-code";
        codeEl.textContent = full.slice(1, -1);
        parent.appendChild(codeEl);
      } else if (full.startsWith("**") && full.endsWith("**")) {
        const strong = document.createElement("strong");
        strong.textContent = full.slice(2, -2);
        parent.appendChild(strong);
      } else if (match[2] && match[3]) {
        const safeHref = sanitizeHttpUrl(match[3]);
        if (safeHref) {
          const link = document.createElement("a");
          link.className = "md-link";
          link.href = safeHref;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = match[2];
          parent.appendChild(link);
        } else {
          parent.appendChild(document.createTextNode(full));
        }
      } else if (match[4] && match[5]) {
        appendFileAppReference(parent, match[4], match[5]);
      } else if (match[6]) {
        const safeHref = sanitizeHttpUrl(match[6]);
        if (safeHref) {
          const link = document.createElement("a");
          link.className = "md-link";
          link.href = safeHref;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = match[6];
          parent.appendChild(link);
        } else {
          parent.appendChild(document.createTextNode(full));
        }
      } else if (match[7]) {
        appendFileAppReference(parent, match[7], match[7]);
      }

      lastIndex = tokenRe.lastIndex;
    }

    if (lastIndex < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  }

  function renderMarkdown(container, rawText) {
    container.textContent = "";
    const text = String(rawText || "");
    if (!text) return;

    const lines = text.replace(/\r\n/g, "\n").split("\n");
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];

      // Fenced code block
      if (line.trim().startsWith("```")) {
        const codeLines = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) i += 1;
        const pre = document.createElement("pre");
        pre.className = "md-pre";
        const code = document.createElement("code");
        code.textContent = codeLines.join("\n");
        pre.appendChild(code);
        container.appendChild(pre);
        continue;
      }

      // Blank line
      if (line.trim() === "") {
        i += 1;
        continue;
      }

      // Headings (# / ## / ###)
      const headingMatch = line.match(/^(#{1,3})\s+(.*)$/);
      if (headingMatch) {
        const level = headingMatch[1].length;
        const tag = level === 1 ? "h3" : level === 2 ? "h4" : "h5";
        const h = document.createElement(tag);
        appendInlineMarkdown(h, headingMatch[2].trim());
        container.appendChild(h);
        i += 1;
        continue;
      }

      // Unordered list
      if (/^\s*[-*]\s+/.test(line)) {
        const ul = document.createElement("ul");
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          const li = document.createElement("li");
          appendInlineMarkdown(li, lines[i].replace(/^\s*[-*]\s+/, ""));
          ul.appendChild(li);
          i += 1;
        }
        container.appendChild(ul);
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        const ol = document.createElement("ol");
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          const li = document.createElement("li");
          appendInlineMarkdown(li, lines[i].replace(/^\s*\d+\.\s+/, ""));
          ol.appendChild(li);
          i += 1;
        }
        container.appendChild(ol);
        continue;
      }

      // Paragraph
      const paraLines = [];
      while (
        i < lines.length &&
        lines[i].trim() !== "" &&
        !lines[i].trim().startsWith("```") &&
        !/^(#{1,3})\s+/.test(lines[i]) &&
        !/^\s*[-*]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i])
      ) {
        paraLines.push(lines[i]);
        i += 1;
      }
      const p = document.createElement("p");
      appendInlineMarkdown(p, paraLines.join("\n"));
      container.appendChild(p);
    }
  }

  /* ----------------------------------------------------------------------
   * Orbit state & rendering
   * -------------------------------------------------------------------- */
  function seedWorkspaceSkills(skills) {
    state.workspaceSkills = Array.isArray(skills) ? skills : [];
    for (const sk of state.workspaceSkills) {
      const id = `skill:${sk.name}`;
      const existing = state.orbitMap.get(id);
      if (existing) {
        existing.manual_only = Boolean(sk.manual_only);
        existing.description = sk.description || existing.description || "";
      } else {
        state.orbitMap.set(id, {
          id,
          kind: "skill",
          name: sk.name,
          status: "idle",
          summary: sk.description || (sk.manual_only ? "Acionamento manual (/comando)" : "Disponível automaticamente"),
          description: sk.description || "",
          manual_only: Boolean(sk.manual_only),
          ts: "",
          count: 0,
          recent: [],
        });
      }
    }
  }

  function mergeOrbitNodes(nodes) {
    if (!Array.isArray(nodes)) return;
    for (const node of nodes) {
      if (!node || !node.id) continue;
      const existing = state.orbitMap.get(node.id);
      if (existing) {
        existing.status = node.status || existing.status;
        existing.summary = node.summary || existing.summary;
        existing.ts = node.ts || existing.ts;
        existing.count =
          typeof node.count === "number" ? node.count : existing.count;
        if (Array.isArray(node.recent) && node.recent.length) {
          existing.recent = node.recent.slice(0, 8);
        }
      } else {
        state.orbitMap.set(node.id, {
          id: node.id,
          kind: node.kind || "tool",
          name: node.name || node.id,
          status: node.status || "idle",
          summary: node.summary || "",
          description: "",
          manual_only: false,
          ts: node.ts || "",
          count: typeof node.count === "number" ? node.count : 1,
          recent: Array.isArray(node.recent) ? node.recent.slice(0, 8) : [],
        });
      }
    }
  }

  function applyOrbitEvent(ev) {
    if (!ev || !ev.id) return;
    const existing = state.orbitMap.get(ev.id);
    const prevStatus = existing ? existing.status : null;
    const ts = ev.ts || new Date().toISOString();
    const status = ev.status || "active";
    const summary = ev.summary || "";

    if (existing) {
      if (status === "active" || (prevStatus !== "active" && status === "done")) {
        existing.count = (existing.count || 0) + 1;
      }
      existing.status = status;
      existing.summary = summary || existing.summary;
      existing.ts = ts;
      if (summary) {
        const recent = existing.recent || [];
        if (
          !recent.length ||
          recent[0].summary !== summary ||
          recent[0].status !== status
        ) {
          recent.unshift({ summary, status, ts });
          existing.recent = recent.slice(0, 8);
        }
      }
    } else {
      state.orbitMap.set(ev.id, {
        id: ev.id,
        kind: ev.kind || "tool",
        name: ev.name || ev.id,
        status,
        summary,
        description: "",
        manual_only: false,
        ts,
        count: 1,
        recent: summary ? [{ summary, status, ts }] : [],
      });
    }

    renderOrbit();
    if (status === "active") {
      els.chatActivityText.textContent = summary || `Acionando ${ev.name}…`;
      announce(`Órbita: ${summary || ev.name}`);
    } else if (status === "error") {
      announce(`Erro na órbita: ${ev.name}`);
    }
  }

  function getSortedOrbitGroups() {
    const all = Array.from(state.orbitMap.values());
    const rank = { active: 0, error: 1, done: 2, idle: 3 };
    const sortFn = (a, b) => {
      const ra = rank[a.status] ?? 4;
      const rb = rank[b.status] ?? 4;
      if (ra !== rb) return ra - rb;
      if ((b.ts || "") !== (a.ts || "")) return (b.ts || "").localeCompare(a.ts || "");
      return (a.name || "").localeCompare(b.name || "");
    };

    const skills = all.filter((n) => n.kind === "skill").sort(sortFn);
    const runtime = all.filter((n) => n.kind !== "skill").sort(sortFn);
    const radar = [...all].sort(sortFn);
    return { skills, runtime, radar };
  }

  function buildSatelliteCard(node) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `satellite-card status-${node.status || "idle"}`;
    if (state.selectedSatelliteId === node.id) {
      btn.classList.add("is-selected");
    }
    btn.dataset.satelliteId = node.id;

    const top = document.createElement("div");
    top.className = "satellite-top";

    const identity = document.createElement("div");
    identity.className = "satellite-identity";

    const dot = document.createElement("span");
    dot.className = `status-dot is-${node.status || "idle"}`;
    dot.setAttribute("aria-hidden", "true");

    const nameEl = document.createElement("span");
    nameEl.className = "satellite-name";
    nameEl.textContent = node.name;

    identity.appendChild(dot);
    identity.appendChild(nameEl);

    const badges = document.createElement("div");
    badges.className = "satellite-badges";

    if (node.kind === "skill") {
      const modePill = document.createElement("span");
      modePill.className = node.manual_only
        ? "sat-pill sat-pill-warn"
        : "sat-pill";
      modePill.textContent = node.manual_only ? "/manual" : "auto";
      badges.appendChild(modePill);
    } else if (node.kind === "subagent") {
      const subPill = document.createElement("span");
      subPill.className = "sat-pill sat-pill-sub";
      subPill.textContent = "sub";
      badges.appendChild(subPill);
    }

    if (node.count > 0) {
      const countPill = document.createElement("span");
      countPill.className =
        node.status === "error"
          ? "sat-pill sat-pill-err"
          : node.status === "done"
          ? "sat-pill sat-pill-ok"
          : "sat-pill";
      countPill.textContent =
        node.status === "done" ? `OK ${node.count}` : `${node.count}x`;
      badges.appendChild(countPill);
    }

    top.appendChild(identity);
    top.appendChild(badges);

    const summary = document.createElement("p");
    summary.className = "satellite-summary";
    summary.textContent =
      node.summary ||
      (node.kind === "skill" ? "Skill pronta na órbita" : "Aguardando acionamento");

    btn.appendChild(top);
    btn.appendChild(summary);
    btn.addEventListener("click", () => selectSatellite(node.id));
    return btn;
  }

  function renderOrbitList(container, items, emptyText) {
    container.textContent = "";
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "state-box";
      empty.textContent = emptyText;
      container.appendChild(empty);
      return;
    }
    for (const node of items) {
      container.appendChild(buildSatelliteCard(node));
    }
  }

  function renderInspector(prefix) {
    const isMobile = prefix === "mobile";
    const box = isMobile ? els.mobileInspector : els.desktopInspector;
    const nameEl = isMobile ? els.mobileInspectorName : els.desktopInspectorName;
    const kindEl = isMobile ? els.mobileInspectorKind : els.desktopInspectorKind;
    const metaEl = isMobile ? els.mobileInspectorMeta : els.desktopInspectorMeta;
    const descEl = isMobile ? els.mobileInspectorDesc : els.desktopInspectorDesc;
    const logEl = isMobile ? els.mobileInspectorLog : els.desktopInspectorLog;

    const node = state.selectedSatelliteId
      ? state.orbitMap.get(state.selectedSatelliteId)
      : null;

    if (!node) {
      box.hidden = true;
      return;
    }

    box.hidden = false;
    nameEl.textContent = node.name;
    const kindVariant =
      node.kind === "subagent"
        ? "subagent"
        : node.status === "error"
        ? "err"
        : node.status === "done"
        ? "ok"
        : node.status === "active"
        ? "warn"
        : "";
    setBadge(kindEl, node.kind, kindVariant);

    const parts = [`status: ${node.status || "idle"}`];
    if (node.kind === "skill") {
      parts.push(node.manual_only ? "modo: /manual" : "modo: auto");
    }
    if (node.count > 0) parts.push(`acionamentos: ${node.count}`);
    const t = formatTime(node.ts);
    if (t) parts.push(`último: ${t}`);
    metaEl.textContent = parts.join(" · ");

    descEl.textContent = node.description || node.summary || "Sem detalhes adicionais.";

    logEl.textContent = "";
    const recent = Array.isArray(node.recent) ? node.recent : [];
    if (!recent.length) {
      const li = document.createElement("li");
      li.className = "inspector-log-item";
      li.textContent = "Nenhuma atividade registrada nesta sessão.";
      logEl.appendChild(li);
    } else {
      for (const item of recent) {
        const li = document.createElement("li");
        li.className = "inspector-log-item";
        const sumSpan = document.createElement("span");
        sumSpan.textContent = item.summary;
        const tsSpan = document.createElement("span");
        tsSpan.className = "inspector-log-ts";
        tsSpan.textContent = `${item.status || ""} · ${formatTime(item.ts)}`;
        li.appendChild(sumSpan);
        li.appendChild(tsSpan);
        logEl.appendChild(li);
      }
    }
  }

  function selectSatellite(nodeId) {
    state.selectedSatelliteId = nodeId;
    renderOrbit();
    renderInspector("desktop");
    renderInspector("mobile");
  }

  function clearSelectedSatellite() {
    state.selectedSatelliteId = null;
    renderOrbit();
    renderInspector("desktop");
    renderInspector("mobile");
  }

  function renderOrbit() {
    const { skills, runtime, radar } = getSortedOrbitGroups();
    const activeCount = radar.filter((n) => n.status === "active").length;
    const usedCount = radar.filter((n) => n.count > 0).length;

    els.orbitSkillsCount.textContent = String(skills.length);
    els.orbitRuntimeCount.textContent = String(runtime.length);
    els.mobileOrbitCount.textContent = String(activeCount || usedCount || radar.length);

    renderOrbitList(
      els.orbitSkillsList,
      skills,
      "Nenhuma skill encontrada em .agents/skills/."
    );
    renderOrbitList(
      els.orbitRuntimeList,
      runtime,
      "Ferramentas e subagentes aparecem aqui ao serem acionados."
    );

    renderOrbitList(
      els.sheetSkillsList,
      skills,
      "Nenhuma skill encontrada em .agents/skills/."
    );
    renderOrbitList(
      els.sheetRuntimeList,
      runtime,
      "Nenhuma ferramenta ou subagente acionado ainda."
    );

    // Mobile horizontal radar strip
    els.mobileRadarPills.textContent = "";
    const radarItems = radar.slice(0, 12);
    if (!radarItems.length) {
      const placeholder = document.createElement("span");
      placeholder.className = "meta-bar";
      placeholder.textContent = "Órbita pronta";
      els.mobileRadarPills.appendChild(placeholder);
    } else {
      for (const node of radarItems) {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = `radar-pill status-${node.status || "idle"}`;
        const dot = document.createElement("span");
        dot.className = `status-dot is-${node.status || "idle"}`;
        dot.setAttribute("aria-hidden", "true");

        const label = document.createElement("span");
        label.className = "radar-pill-label";
        label.textContent =
          node.status === "active" && node.summary
            ? `${node.name}: ${node.summary}`
            : node.name;

        pill.appendChild(dot);
        pill.appendChild(label);
        pill.addEventListener("click", () => {
          selectSatellite(node.id);
          openOrbitSheet();
        });
        els.mobileRadarPills.appendChild(pill);
      }
    }

    renderInspector("desktop");
    renderInspector("mobile");
  }

  function openOrbitSheet() {
    state.sheetOpen = true;
    els.orbitSheetBackdrop.hidden = false;
    els.orbitSheet.hidden = false;
    els.btnCloseOrbitSheet.focus();
  }

  function closeOrbitSheet() {
    if (!state.sheetOpen) return;
    state.sheetOpen = false;
    els.orbitSheetBackdrop.hidden = true;
    els.orbitSheet.hidden = true;
    els.btnOpenOrbitSheet.focus();
  }

  /* ----------------------------------------------------------------------
   * Chat rendering & controls
   * -------------------------------------------------------------------- */
  function updateBridgeControls() {
    const running =
      state.bridgeStatus === "running" || state.bridgeStatus === "stopping";

    if (!state.agyAvailable) {
      setBadge(els.chatStatusBadge, "agy ausente", "err");
    } else if (state.bridgeStatus === "running") {
      setBadge(els.chatStatusBadge, "Rodando…", "warn");
    } else if (state.bridgeStatus === "stopping") {
      setBadge(els.chatStatusBadge, "Parando…", "warn");
    } else if (state.bridgeStatus === "error") {
      setBadge(els.chatStatusBadge, "Erro", "err");
    } else {
      setBadge(els.chatStatusBadge, "Pronto", "ok");
    }

    els.chatConvLabel.textContent = state.conversationId
      ? `Sessão ${state.conversationId.slice(0, 8)}`
      : "Nova sessão";

    els.btnChatSend.disabled = running || !state.agyAvailable;
    els.btnChatSend.hidden = running;
    els.btnChatStop.hidden = !running;
    els.btnChatStop.disabled = state.bridgeStatus === "stopping";
    els.btnNewChat.disabled = running;

    els.chatActivityBar.hidden = !running;
    els.chatActivityBar.setAttribute("aria-busy", running ? "true" : "false");
    if (!running) {
      els.chatActivityText.textContent = "Processando turno no agy…";
    }
  }

  function showChatError(message, allowRetry) {
    const cleaned = String(message || "").trim();
    if (!cleaned) {
      hideChatError();
      return;
    }
    els.chatErrorBanner.hidden = false;
    els.chatErrorText.textContent = cleaned;
    els.btnChatRetry.hidden = !(allowRetry && state.lastUserMessage);
  }

  function hideChatError() {
    els.chatErrorBanner.hidden = true;
    els.chatErrorText.textContent = "";
    els.btnChatRetry.hidden = true;
  }

  function formatUsageSummary(usage) {
    if (!usage || typeof usage !== "object") return "";
    if (typeof usage.total_tokens === "number") {
      return `${usage.total_tokens} tokens`;
    }
    if (
      typeof usage.input_tokens === "number" ||
      typeof usage.output_tokens === "number"
    ) {
      const inp = usage.input_tokens || 0;
      const out = usage.output_tokens || 0;
      return `${inp + out} tokens`;
    }
    return "";
  }

  function renderChatThread() {
    const stickToBottom =
      els.chatThread.scrollHeight -
        els.chatThread.scrollTop -
        els.chatThread.clientHeight <
      80;

    els.chatThread.textContent = "";

    if (!state.messages.length) {
      els.chatThread.appendChild(els.chatEmpty);
      els.chatEmpty.hidden = false;
      return;
    }

    els.chatEmpty.hidden = true;

    for (const msg of state.messages) {
      const row = document.createElement("article");
      row.className = `msg-row role-${msg.role === "user" ? "user" : "assistant"}`;
      row.dataset.msgId = msg.id || "";

      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";

      if (msg.role === "user") {
        bubble.textContent = msg.text || "";
      } else {
        const mdWrap = document.createElement("div");
        mdWrap.className = "md-body";
        if (msg.text) {
          renderMarkdown(mdWrap, msg.text);
        } else if (msg.status === "running") {
          const waiting = document.createElement("p");
          waiting.textContent = "Aguardando resposta do agy…";
          mdWrap.appendChild(waiting);
        } else if (msg.status === "cancelled") {
          const cancelled = document.createElement("p");
          cancelled.textContent = "Turno interrompido pelo usuário.";
          mdWrap.appendChild(cancelled);
        } else {
          const empty = document.createElement("p");
          empty.textContent = "(sem texto de resposta)";
          mdWrap.appendChild(empty);
        }
        bubble.appendChild(mdWrap);
      }

      const meta = document.createElement("div");
      meta.className = "msg-meta";
      const metaParts = [msg.role === "user" ? "Você" : "agy"];
      const t = formatTime(msg.ts);
      if (t) metaParts.push(t);
      if (msg.role !== "user") {
        if (msg.status === "cancelled") metaParts.push("interrompido");
        else if (msg.status === "error") metaParts.push("erro");
        const dur = formatDuration(msg.duration_ms);
        if (dur) metaParts.push(dur);
        const tok = formatUsageSummary(msg.usage);
        if (tok) metaParts.push(tok);
      }
      meta.textContent = metaParts.join(" · ");

      row.appendChild(bubble);
      row.appendChild(meta);

      if (msg.role !== "user" && msg.status !== "running" && msg.text && state.previewApps.length) {
        const mentioned = state.previewApps.filter(
          (app) => app.url && msg.text.includes(app.slug)
        );
        if (mentioned.length) {
          const previewBar = document.createElement("div");
          previewBar.className = "msg-preview-bar";
          for (const app of mentioned) {
            const safeUrl = sanitizeHttpUrl(app.url);
            if (!safeUrl) continue;
            const link = document.createElement("a");
            link.className = "app-preview-chip";
            link.href = safeUrl;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = `Abrir ${app.slug} ↗`;
            previewBar.appendChild(link);
          }
          if (previewBar.childElementCount > 0) {
            row.appendChild(previewBar);
          }
        }
      }

      els.chatThread.appendChild(row);
    }

    if (stickToBottom) {
      els.chatThread.scrollTop = els.chatThread.scrollHeight;
    }
  }

  function getOrCreateAssistantMessage(runId) {
    const id = `a-${runId}`;
    let found = state.messages.find((m) => m.id === id);
    if (!found) {
      found = {
        id,
        role: "assistant",
        text: "",
        ts: new Date().toISOString(),
        run_id: runId,
        status: "running",
      };
      state.messages.push(found);
    }
    return found;
  }

  async function loadChatState() {
    if (state.chatStatePromise) {
      return state.chatStatePromise;
    }

    state.chatStatePromise = (async () => {
      try {
        const { response, data } = await fetchJson("/api/chat/state");
        if (!response.ok || !data) {
          throw new Error((data && data.error) || `HTTP ${response.status}`);
        }

        state.bridgeStatus = data.status || "idle";
        state.agyAvailable = Boolean(data.agy_available);
        state.conversationId = data.conversation_id || null;
        state.activeRunId = data.run_id || null;
        if (typeof data.last_event_id === "number") {
          state.lastEventId = Math.max(state.lastEventId, data.last_event_id);
        }

        seedWorkspaceSkills(data.skills || []);
        mergeOrbitNodes(data.orbit_nodes || []);

        if (Array.isArray(data.history)) {
          state.messages = data.history.map((m) => ({ ...m }));
        }

        if (!state.agyAvailable) {
          showChatError(
            "CLI 'agy' não detectado neste ambiente. Confirme o PATH/bootstrap.",
            false
          );
        } else if (data.last_error && state.bridgeStatus === "error") {
          showChatError(data.last_error, true);
        } else {
          hideChatError();
        }

        updateBridgeControls();
        renderOrbit();
        renderChatThread();
      } catch (err) {
        showChatError(
          `Não foi possível carregar estado do chat: ${err.message}`,
          false
        );
      } finally {
        state.chatStatePromise = null;
      }
    })();

    return state.chatStatePromise;
  }

  function disconnectStream() {
    if (state.reconnectTimer) {
      window.clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
    }
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
    }
  }

  function connectStream(force) {
    if (!force && state.eventSource && state.eventSource.readyState !== 2) {
      return;
    }
    disconnectStream();
    if (typeof window.EventSource !== "function") {
      showChatError("Este navegador não suporta EventSource (SSE).", false);
      return;
    }

    const query =
      state.lastEventId > 0 ? `?last_event_id=${state.lastEventId}` : "";
    const es = new EventSource(`/api/chat/stream${query}`);
    state.eventSource = es;

    const recordId = (ev) => {
      if (ev.lastEventId) {
        const parsed = Number.parseInt(ev.lastEventId, 10);
        if (!Number.isNaN(parsed) && parsed > state.lastEventId) {
          state.lastEventId = parsed;
        }
      }
    };

    es.addEventListener("session", (ev) => {
      recordId(ev);
      try {
        const data = JSON.parse(ev.data);
        state.bridgeStatus = data.status || state.bridgeStatus;
        if ("conversation_id" in data) {
          state.conversationId = data.conversation_id || null;
        }
        if ("run_id" in data) {
          state.activeRunId = data.run_id || null;
        }
        if (typeof data.agy_available === "boolean") {
          state.agyAvailable = data.agy_available;
        }
        if (state.bridgeStatus === "idle" || state.bridgeStatus === "running") {
          if (state.agyAvailable) hideChatError();
        }
        updateBridgeControls();
      } catch {
        // ignore malformed event
      }
    });

    es.addEventListener("text_delta", (ev) => {
      recordId(ev);
      try {
        const data = JSON.parse(ev.data);
        const runId = data.run_id || state.activeRunId || "stream";
        const msg = getOrCreateAssistantMessage(runId);
        msg.text = (msg.text || "") + (data.text || "");
        msg.status = "running";
        // Do NOT call announce() on text_delta tokens
        renderChatThread();
      } catch {
        // ignore
      }
    });

    es.addEventListener("orbit", (ev) => {
      recordId(ev);
      try {
        const data = JSON.parse(ev.data);
        applyOrbitEvent(data);
      } catch {
        // ignore
      }
    });

    es.addEventListener("result", (ev) => {
      recordId(ev);
      try {
        const data = JSON.parse(ev.data);
        const runId = data.run_id || state.activeRunId;
        if (data.conversation_id) {
          state.conversationId = data.conversation_id;
        }
        if (runId) {
          const msg = getOrCreateAssistantMessage(runId);
          msg.status = data.status || "ok";
          msg.duration_ms = data.duration_ms;
          if (data.usage) msg.usage = data.usage;
        }
        state.bridgeStatus = data.status === "error" ? "error" : "idle";
        state.activeRunId = null;
        updateBridgeControls();
        renderChatThread();
        loadApps();
        if (data.status === "cancelled") {
          announce("Turno do agente interrompido.");
        } else if (data.status === "error") {
          announce("Turno encerrado com erro.");
        } else {
          announce("Resposta do agente concluída.");
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("error", (ev) => {
      // Custom server-sent `event: error` carries JSON data; native network error does not.
      if (ev && typeof ev.data === "string" && ev.data.trim()) {
        recordId(ev);
        try {
          const data = JSON.parse(ev.data);
          showChatError(
            data.message || "Erro na execução do agente.",
            true
          );
          announce("Erro reportado pelo agente.");
        } catch {
          showChatError("Erro inesperado no stream do agente.", true);
        }
        return;
      }

      if (es.readyState === 2) {
        showChatError(
          "Conexão SSE interrompida. Tentando reconectar automaticamente…",
          false
        );
        if (!state.reconnectTimer) {
          state.reconnectTimer = window.setTimeout(() => {
            state.reconnectTimer = null;
            syncChatAndStream(false);
          }, 2500);
        }
      }
    });
  }

  async function sendChatMessage(rawMessage, options) {
    const opts = options || {};
    const text = String(rawMessage || "").trim();
    if (!text) {
      els.chatInput.focus();
      return;
    }

    hideChatError();
    state.lastUserMessage = text;

    const payload = { message: text };
    if (opts.forceNewConversation) {
      payload.conversation_id = "";
    } else if (state.conversationId) {
      payload.conversation_id = state.conversationId;
    }

    try {
      const { response, data } = await fetchJson("/api/chat/send", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Harness-UI": "1",
        },
        body: JSON.stringify(payload),
      });

      if (response.status === 409) {
        showChatError(
          (data && data.error) || "Já existe um turno em andamento.",
          false
        );
        return;
      }

      if (!response.ok || !data) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }

      els.chatInput.value = "";
      state.bridgeStatus = "running";
      state.activeRunId = data.run_id || null;
      if ("conversation_id" in data) {
        state.conversationId = data.conversation_id || state.conversationId;
      }

      const ts = new Date().toISOString();
      const userId = `u-${data.run_id}`;
      if (!state.messages.some((m) => m.id === userId)) {
        state.messages.push({
          id: userId,
          role: "user",
          text,
          ts,
          run_id: data.run_id,
        });
      }
      getOrCreateAssistantMessage(data.run_id);

      updateBridgeControls();
      renderChatThread();
      announce("Mensagem enviada ao agente.");
    } catch (err) {
      showChatError(`Falha ao enviar mensagem: ${err.message}`, true);
    }
  }

  async function stopChatTurn() {
    try {
      els.btnChatStop.disabled = true;
      const { response, data } = await fetchJson("/api/chat/stop", {
        method: "POST",
        headers: {
          "X-Harness-UI": "1",
        },
      });
      if (!response.ok) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }
      announce("Solicitando parada do agente.");
    } catch (err) {
      showChatError(`Erro ao parar turno: ${err.message}`, false);
    } finally {
      updateBridgeControls();
    }
  }

  function startNewConversation() {
    state.conversationId = null;
    state.messages = [];
    hideChatError();
    updateBridgeControls();
    renderChatThread();
    els.chatInput.focus();
    announce("Nova conversa iniciada.");
  }

  /* ----------------------------------------------------------------------
   * Preview Apps (Fabrica strip + Status cards)
   * -------------------------------------------------------------------- */
  function applyPreviewAppsData(data) {
    state.previewEnabled = Boolean(data && data.preview_enabled);
    state.previewPort =
      data && typeof data.preview_port === "number" ? data.preview_port : null;
    state.previewNote = (data && data.preview_note) || null;
    const apps = Array.isArray(data && data.apps) ? data.apps : [];
    state.previewApps = apps;
    state.previewAppsMap = new Map();
    for (const item of apps) {
      if (item && item.slug) {
        state.previewAppsMap.set(item.slug, item);
      }
    }
    renderFabricaAppsBar();
    renderStatusApps();
    if (state.messages.length) {
      renderChatThread();
    }
  }

  function renderFabricaAppsBar() {
    els.fabricaAppsList.textContent = "";
    if (!state.previewApps.length) {
      els.fabricaAppsBar.hidden = true;
      return;
    }

    els.fabricaAppsBar.hidden = false;
    for (const app of state.previewApps) {
      const safeUrl = app.url ? sanitizeHttpUrl(app.url) : null;
      if (safeUrl) {
        const link = document.createElement("a");
        link.className = "app-preview-chip";
        link.href = safeUrl;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = `Abrir ${app.slug} ↗`;
        els.fabricaAppsList.appendChild(link);
      } else {
        const pill = document.createElement("span");
        pill.className = "app-preview-chip is-disabled";
        pill.title = app.url_reason || "Preview indisponível";
        pill.textContent = `${app.slug} (sem preview)`;
        els.fabricaAppsList.appendChild(pill);
      }
    }
  }

  function renderStatusApps() {
    els.appsList.textContent = "";

    if (!state.previewEnabled && state.previewApps.length) {
      els.appsPreviewNotice.hidden = false;
      els.appsPreviewNotice.textContent =
        state.previewNote ||
        "Servidor de preview isolado está desativado no momento.";
    } else {
      els.appsPreviewNotice.hidden = true;
      els.appsPreviewNotice.textContent = "";
    }

    const combinedSlugs = Array.from(
      new Set([
        ...state.statusAppSlugs,
        ...state.previewApps.map((item) => item.slug),
      ])
    ).sort((a, b) => a.localeCompare(b));

    if (!combinedSlugs.length) {
      const emptyBox = document.createElement("span");
      emptyBox.className = "state-box";
      emptyBox.textContent = "Nenhum app encontrado em apps/.";
      els.appsList.appendChild(emptyBox);
      return;
    }

    for (const slug of combinedSlugs) {
      const previewInfo = state.previewAppsMap.get(slug) || null;
      const card = document.createElement("div");
      card.className = "app-row-card";

      const info = document.createElement("div");
      info.className = "app-row-info";

      const nameEl = document.createElement("span");
      nameEl.className = "app-row-slug";
      nameEl.textContent = slug;

      const metaEl = document.createElement("span");
      metaEl.className = "app-row-meta";
      if (previewInfo) {
        const updatedLabel = formatTime(previewInfo.updated_at);
        metaEl.textContent = updatedLabel
          ? `index.html pronto · atualizado às ${updatedLabel}`
          : "index.html pronto";
      } else {
        metaEl.textContent = "Sem index.html";
      }

      info.appendChild(nameEl);
      info.appendChild(metaEl);
      card.appendChild(info);

      if (previewInfo) {
        const safeUrl = previewInfo.url ? sanitizeHttpUrl(previewInfo.url) : null;
        if (safeUrl) {
          const openLink = document.createElement("a");
          openLink.className = "btn btn-secondary btn-compact app-open-btn";
          openLink.href = safeUrl;
          openLink.target = "_blank";
          openLink.rel = "noopener noreferrer";
          openLink.textContent = "Abrir app ↗";
          card.appendChild(openLink);
        } else {
          const reasonBadge = document.createElement("span");
          reasonBadge.className = "badge badge-warn";
          reasonBadge.title =
            previewInfo.url_reason || "Preview indisponível para este host.";
          reasonBadge.textContent = "Preview indisponível";
          card.appendChild(reasonBadge);
        }
      }

      els.appsList.appendChild(card);
    }
  }

  async function loadApps() {
    try {
      const { response, data } = await fetchJson("/api/apps");
      if (!response.ok || !data) return;
      applyPreviewAppsData(data);
    } catch {
      // keep previous apps snapshot gracefully
    }
  }

  /* ----------------------------------------------------------------------
   * Status, Docs & Verify (preserved intact)
   * -------------------------------------------------------------------- */
  function renderStatusSkills(skills) {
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
      desc.textContent = skill.description || "Sem descrição.";

      li.appendChild(top);
      li.appendChild(desc);
      els.skillsList.appendChild(li);
    }
  }

  async function loadStatus() {
    els.statusState.hidden = false;
    els.statusState.className = "state-box";
    els.statusState.textContent = "Carregando status do repositório…";
    els.statusContent.hidden = true;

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

      state.statusAppSlugs = Array.isArray(data.apps) ? data.apps : [];
      if ("preview_apps" in data) {
        applyPreviewAppsData({
          preview_enabled: data.preview_enabled,
          preview_port: data.preview_port,
          preview_note: data.preview_note,
          apps: data.preview_apps,
        });
      } else {
        renderStatusApps();
      }

      const skills = Array.isArray(data.skills) ? data.skills : [];
      renderStatusSkills(skills);
      seedWorkspaceSkills(skills);
      renderOrbit();

      els.statusState.hidden = true;
      els.statusContent.hidden = false;
    } catch (err) {
      const msg = `Erro ao carregar status: ${err.message}`;
      els.headerBranch.textContent = "erro";
      setBadge(els.statusBranchBadge, "erro", "err");
      renderErrorBox(els.statusState, msg, loadStatus);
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
    els.verifyOutput.textContent = "Aguardando saída de ./scripts/verify.sh…";
    announce("Verificação iniciada.");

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
          (data && data.error) || "Já existe uma verificação em andamento.";
        return;
      }

      if (!response.ok || !data) {
        throw new Error((data && data.error) || `HTTP ${response.status}`);
      }

      state.verifyOutput = data.output || "";
      els.verifyOutput.textContent = state.verifyOutput || "(sem saída)";
      els.btnCopyVerify.disabled = !state.verifyOutput;

      const durationText =
        typeof data.duration_s === "number" ? `${data.duration_s.toFixed(2)}s` : "?";
      els.verifyMeta.textContent = `Exit code: ${data.exit_code} · Duração: ${durationText}`;

      if (data.timed_out) {
        setBadge(els.verifyBadge, "Timeout", "err");
        announce("Verificação expirou por timeout.");
      } else if (data.ok) {
        setBadge(els.verifyBadge, "OK (0)", "ok");
        announce("Verificação concluída com sucesso.");
      } else {
        setBadge(els.verifyBadge, `Erro (${data.exit_code})`, "err");
        announce(`Verificação falhou com código ${data.exit_code}.`);
      }

      if (data.truncated) {
        els.verifyWarning.hidden = false;
        els.verifyWarning.textContent =
          "A saída excedeu o limite seguro e foi truncada no servidor.";
      }
    } catch (err) {
      setBadge(els.verifyBadge, "Falha", "err");
      els.verifyMeta.textContent = `Erro ao chamar /api/verify: ${err.message}`;
      els.verifyOutput.textContent = `Não foi possível executar ./scripts/verify.sh.\nDetalhes: ${err.message}`;
      announce("Falha ao executar verificação.");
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
    for (const tab of els.navTabs) {
      tab.addEventListener("click", () => {
        setActiveTab(tab.dataset.tab);
      });
    }

    els.btnTheme.addEventListener("click", () => {
      const next =
        state.themeMode === "auto"
          ? "light"
          : state.themeMode === "light"
          ? "dark"
          : "auto";
      applyTheme(next);
    });

    els.btnRefresh.addEventListener("click", () => {
      loadStatus();
      loadDocs();
      loadApps();
      loadChatState();
      announce("Atualizando dados do painel.");
    });

    // Chat form & composer shortcuts
    els.chatForm.addEventListener("submit", (ev) => {
      ev.preventDefault();
      sendChatMessage(els.chatInput.value);
    });

    els.chatInput.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") {
        ev.preventDefault();
        sendChatMessage(els.chatInput.value);
      }
    });

    els.btnChatStop.addEventListener("click", stopChatTurn);
    els.btnNewChat.addEventListener("click", startNewConversation);
    els.btnChatReconnect.addEventListener("click", () => {
      hideChatError();
      syncChatAndStream(true);
    });
    els.btnChatRetry.addEventListener("click", () => {
      if (state.lastUserMessage) {
        sendChatMessage(state.lastUserMessage);
      }
    });

    // Quick chips & starter chips only fill composer
    for (const chip of els.fillButtons) {
      chip.addEventListener("click", () => {
        const snippet = chip.dataset.fill || "";
        if (!snippet) return;
        const current = els.chatInput.value;
        if (snippet.startsWith("/") && current.trim() && !current.trim().startsWith("/")) {
          els.chatInput.value = `${snippet}${current}`;
        } else {
          els.chatInput.value = snippet;
        }
        els.chatInput.focus();
        els.chatInput.setSelectionRange(
          els.chatInput.value.length,
          els.chatInput.value.length
        );
      });
    }

    // Orbit inspector & mobile sheet
    els.btnOpenOrbitSheet.addEventListener("click", openOrbitSheet);
    els.btnCloseOrbitSheet.addEventListener("click", closeOrbitSheet);
    els.orbitSheetBackdrop.addEventListener("click", closeOrbitSheet);
    els.btnCloseDesktopInspector.addEventListener("click", clearSelectedSatellite);
    els.btnCloseMobileInspector.addEventListener("click", clearSelectedSatellite);

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (state.sheetOpen) closeOrbitSheet();
        else if (state.selectedSatelliteId) clearSelectedSatellite();
      }
    });

    // Verify & Docs
    els.btnRunVerify.addEventListener("click", runVerify);
    els.btnCopyVerify.addEventListener("click", () =>
      copyText(state.verifyOutput, els.btnCopyVerify, "Copiar saída")
    );
    els.btnCopyDoc.addEventListener("click", () =>
      copyText(state.selectedDocContent, els.btnCopyDoc, "Copiar")
    );

    setupWrapToggle(els.btnWrapVerify, els.verifyOutput);
    setupWrapToggle(els.btnWrapDoc, els.docContent);

    window.addEventListener("beforeunload", disconnectStream);
  }

  initTheme();
  bindEvents();
  hideChatError();
  updateBridgeControls();
  renderInspector("desktop");
  renderInspector("mobile");
  setActiveTab("fabrica", { syncChat: false });
  loadStatus();
  loadDocs();
  loadApps();
  syncChatAndStream(false);
})();
