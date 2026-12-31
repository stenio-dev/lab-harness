(() => {
  "use strict";

  const STORAGE_KEY = "teste-tarefas:v1:tasks";
  const THEME_KEY = "teste-tarefas:v1:theme";

  /** @type {{ tasks: Array<{ id: string, title: string, completed: boolean, createdAt: number }>, filter: "all" | "pending" | "completed", editingId: string | null }} */
  const state = {
    tasks: [],
    filter: "all",
    editingId: null,
  };

  const elements = {
    root: document.documentElement,
    form: document.getElementById("task-form"),
    input: document.getElementById("task-input"),
    list: document.getElementById("task-list"),
    summary: document.getElementById("task-summary"),
    emptyState: document.getElementById("empty-state"),
    emptyTitle: document.getElementById("empty-title"),
    emptyDescription: document.getElementById("empty-description"),
    clearCompletedBtn: document.getElementById("clear-completed-btn"),
    filterButtons: Array.from(document.querySelectorAll(".filter-btn")),
    countBadges: {
      all: document.querySelector('[data-count="all"]'),
      pending: document.querySelector('[data-count="pending"]'),
      completed: document.querySelector('[data-count="completed"]'),
    },
    errorBanner: document.getElementById("error-banner"),
    errorMessage: document.getElementById("error-message"),
    errorDismiss: document.getElementById("error-dismiss"),
    liveStatus: document.getElementById("live-status"),
    themeToggle: document.getElementById("theme-toggle"),
    themeToggleLabel: document.getElementById("theme-toggle-label"),
  };

  function generateId() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return `task-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
  }

  function announce(message) {
    elements.liveStatus.textContent = "";
    window.setTimeout(() => {
      elements.liveStatus.textContent = message;
    }, 20);
  }

  function showError(message) {
    elements.errorMessage.textContent = message;
    elements.errorBanner.hidden = false;
  }

  function clearError() {
    elements.errorBanner.hidden = true;
    elements.errorMessage.textContent = "";
  }

  function loadTasks() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        return [];
      }
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) {
        throw new Error("Formato de lista inválido no localStorage.");
      }
      return parsed
        .filter(
          (item) =>
            item &&
            typeof item === "object" &&
            typeof item.id === "string" &&
            typeof item.title === "string" &&
            item.title.trim().length > 0
        )
        .map((item) => ({
          id: item.id,
          title: item.title.trim(),
          completed: Boolean(item.completed),
          createdAt: typeof item.createdAt === "number" ? item.createdAt : Date.now(),
        }));
    } catch (_error) {
      showError(
        "Não foi possível ler as tarefas salvas no navegador. Novos itens serão mantidos nesta sessão."
      );
      return [];
    }
  }

  function saveTasks() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state.tasks));
      return true;
    } catch (_error) {
      showError(
        "Não foi possível salvar no localStorage (armazenamento indisponível ou cheio)."
      );
      return false;
    }
  }

  function getPreferredTheme() {
    try {
      const stored = window.localStorage.getItem(THEME_KEY);
      if (stored === "light" || stored === "dark") {
        return stored;
      }
    } catch (_error) {
      // Ignore storage access errors for theme preference
    }
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
    return "light";
  }

  function applyTheme(theme, persist) {
    elements.root.setAttribute("data-theme", theme);
    const isDark = theme === "dark";
    elements.themeToggle.setAttribute("aria-pressed", String(isDark));
    elements.themeToggleLabel.textContent = isDark ? "Tema claro" : "Tema escuro";

    if (persist) {
      try {
        window.localStorage.setItem(THEME_KEY, theme);
      } catch (_error) {
        // Ignore storage write errors for theme preference
      }
    }
  }

  function getFilteredTasks() {
    if (state.filter === "pending") {
      return state.tasks.filter((task) => !task.completed);
    }
    if (state.filter === "completed") {
      return state.tasks.filter((task) => task.completed);
    }
    return state.tasks;
  }

  function addTask(rawTitle) {
    const title = rawTitle.trim();
    if (!title) {
      showError("Digite um texto antes de adicionar uma tarefa.");
      elements.input.focus();
      return;
    }

    clearError();
    state.tasks.unshift({
      id: generateId(),
      title,
      completed: false,
      createdAt: Date.now(),
    });
    saveTasks();
    render();
    announce(`Tarefa adicionada: ${title}`);
    elements.input.value = "";
    elements.input.focus();
  }

  function toggleTask(id) {
    const task = state.tasks.find((item) => item.id === id);
    if (!task) {
      return;
    }
    task.completed = !task.completed;
    saveTasks();
    render();
    announce(
      task.completed
        ? `Tarefa concluída: ${task.title}`
        : `Tarefa marcada como pendente: ${task.title}`
    );
  }

  function deleteTask(id) {
    const index = state.tasks.findIndex((item) => item.id === id);
    if (index === -1) {
      return;
    }
    const [removed] = state.tasks.splice(index, 1);
    if (state.editingId === id) {
      state.editingId = null;
    }
    saveTasks();
    render();
    announce(`Tarefa removida: ${removed.title}`);
  }

  function startEditing(id) {
    state.editingId = id;
    render();
    const editInput = elements.list.querySelector('[data-edit-input="true"]');
    if (editInput) {
      editInput.focus();
      editInput.setSelectionRange(editInput.value.length, editInput.value.length);
    }
  }

  function cancelEditing() {
    state.editingId = null;
    render();
  }

  function saveEditing(id, rawTitle) {
    const title = rawTitle.trim();
    if (!title) {
      showError("O título da tarefa não pode ficar vazio.");
      return;
    }
    const task = state.tasks.find((item) => item.id === id);
    if (!task) {
      state.editingId = null;
      render();
      return;
    }
    clearError();
    task.title = title;
    state.editingId = null;
    saveTasks();
    render();
    announce(`Tarefa atualizada: ${title}`);
  }

  function clearCompleted() {
    const completedCount = state.tasks.filter((task) => task.completed).length;
    if (completedCount === 0) {
      return;
    }
    state.tasks = state.tasks.filter((task) => !task.completed);
    if (state.editingId && !state.tasks.some((task) => task.id === state.editingId)) {
      state.editingId = null;
    }
    saveTasks();
    render();
    announce(
      completedCount === 1
        ? "1 tarefa concluída removida."
        : `${completedCount} tarefas concluídas removidas.`
    );
  }

  function renderCounts() {
    const total = state.tasks.length;
    const completed = state.tasks.filter((task) => task.completed).length;
    const pending = total - completed;

    elements.countBadges.all.textContent = String(total);
    elements.countBadges.pending.textContent = String(pending);
    elements.countBadges.completed.textContent = String(completed);

    elements.summary.textContent =
      pending === 1 ? "1 pendente" : `${pending} pendentes`;

    elements.clearCompletedBtn.hidden = completed === 0;

    for (const button of elements.filterButtons) {
      const isSelected = button.dataset.filter === state.filter;
      button.setAttribute("aria-pressed", String(isSelected));
    }
  }

  function renderEmptyState(visibleCount) {
    if (visibleCount > 0) {
      elements.emptyState.hidden = true;
      return;
    }

    elements.emptyState.hidden = false;

    if (state.tasks.length === 0) {
      elements.emptyTitle.textContent = "Nenhuma tarefa por aqui ainda.";
      elements.emptyDescription.textContent =
        "Adicione sua primeira tarefa acima para começar.";
    } else if (state.filter === "pending") {
      elements.emptyTitle.textContent = "Nenhuma tarefa pendente.";
      elements.emptyDescription.textContent =
        "Todas as suas tarefas estão concluídas.";
    } else {
      elements.emptyTitle.textContent = "Nenhuma tarefa concluída.";
      elements.emptyDescription.textContent =
        "Marque uma tarefa como feita para vê-la aqui.";
    }
  }

  function createTaskElement(task) {
    const li = document.createElement("li");
    li.className = task.completed ? "task-item is-completed" : "task-item";

    if (state.editingId === task.id) {
      const editForm = document.createElement("form");
      editForm.className = "task-edit-form";

      const label = document.createElement("label");
      label.className = "sr-only";
      label.setAttribute("for", `edit-${task.id}`);
      label.textContent = "Editar título da tarefa";

      const editInput = document.createElement("input");
      editInput.type = "text";
      editInput.id = `edit-${task.id}`;
      editInput.className = "text-input";
      editInput.maxLength = 200;
      editInput.value = task.title;
      editInput.dataset.editInput = "true";

      const actions = document.createElement("div");
      actions.className = "task-edit-actions";

      const saveBtn = document.createElement("button");
      saveBtn.type = "submit";
      saveBtn.className = "btn btn-primary btn-sm";
      saveBtn.textContent = "Salvar";

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn btn-ghost btn-sm";
      cancelBtn.textContent = "Cancelar";
      cancelBtn.addEventListener("click", cancelEditing);

      editInput.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          cancelEditing();
        }
      });

      editForm.addEventListener("submit", (event) => {
        event.preventDefault();
        saveEditing(task.id, editInput.value);
      });

      actions.append(saveBtn, cancelBtn);
      editForm.append(label, editInput, actions);
      li.append(editForm);
      return li;
    }

    const checkboxLabel = document.createElement("label");
    checkboxLabel.className = "task-checkbox-wrap";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "task-checkbox";
    checkbox.checked = task.completed;
    checkbox.setAttribute(
      "aria-label",
      task.completed
        ? `Desmarcar tarefa concluída: ${task.title}`
        : `Marcar tarefa como concluída: ${task.title}`
    );
    checkbox.addEventListener("change", () => toggleTask(task.id));
    checkboxLabel.append(checkbox);

    const content = document.createElement("div");
    content.className = "task-content";

    const text = document.createElement("p");
    text.className = "task-text";
    text.textContent = task.title;
    content.append(text);

    const actions = document.createElement("div");
    actions.className = "task-actions";

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn btn-ghost btn-sm";
    editBtn.textContent = "Editar";
    editBtn.setAttribute("aria-label", `Editar tarefa: ${task.title}`);
    editBtn.addEventListener("click", () => startEditing(task.id));

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "btn btn-danger-ghost btn-sm";
    deleteBtn.textContent = "Excluir";
    deleteBtn.setAttribute("aria-label", `Excluir tarefa: ${task.title}`);
    deleteBtn.addEventListener("click", () => deleteTask(task.id));

    actions.append(editBtn, deleteBtn);
    li.append(checkboxLabel, content, actions);
    return li;
  }

  function render() {
    renderCounts();
    const visibleTasks = getFilteredTasks();
    elements.list.textContent = "";

    const fragment = document.createDocumentFragment();
    for (const task of visibleTasks) {
      fragment.append(createTaskElement(task));
    }
    elements.list.append(fragment);
    renderEmptyState(visibleTasks.length);
  }

  function bindEvents() {
    elements.form.addEventListener("submit", (event) => {
      event.preventDefault();
      addTask(elements.input.value);
    });

    for (const button of elements.filterButtons) {
      button.addEventListener("click", () => {
        const nextFilter = button.dataset.filter;
        if (nextFilter === "all" || nextFilter === "pending" || nextFilter === "completed") {
          state.filter = nextFilter;
          state.editingId = null;
          render();
        }
      });
    }

    elements.clearCompletedBtn.addEventListener("click", clearCompleted);
    elements.errorDismiss.addEventListener("click", clearError);

    elements.themeToggle.addEventListener("click", () => {
      const current = elements.root.getAttribute("data-theme") || getPreferredTheme();
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next, true);
    });
  }

  function init() {
    applyTheme(getPreferredTheme(), false);
    state.tasks = loadTasks();
    bindEvents();
    render();
  }

  init();
})();
