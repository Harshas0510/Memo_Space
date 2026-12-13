const notesGrid = document.querySelector("#notes-grid");
const noteDialog = document.querySelector("#note-dialog");
const noteForm = document.querySelector("#note-form");
const reminderDialog = document.querySelector("#reminder-dialog");
const reminderForm = document.querySelector("#reminder-form");
const securityDialog = document.querySelector("#security-dialog");
const securityForm = document.querySelector("#security-form");
const reminderSections = document.querySelector("#reminder-sections");
const toast = document.querySelector("#toast");
const themeToggle = document.querySelector("#theme-toggle");
const themeColorMeta = document.querySelector('meta[name="theme-color"]');

let view = "home";
let notes = [];
let reminders = [];
let csrfToken = null;
let toastTimer;
let syncTimer;
let noteTotal = 0;
let homeStats = { favorites: 0, pinned: 0, pendingReminders: 0 };
let editingPrivateNote = false;
let editingNoteData = null;
let securityMode = "unlock";
let privateLockTimer;
let pendingPrivacyNoteId = null;
let pendingNotesExport = false;
let pendingNotesImport = null;
let privateSessionActive = false;
let noteSearchTimer;
let notesLoadSequence = 0;

async function api(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { "Content-Type": "application/json", ...options.headers };
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }
  const response = await fetch(url, {
    ...options,
    headers,
  });
  const data = await response.json().catch(() => ({}));
  const privateSessionExpiresIn = response.headers.get("X-Private-Session-Expires-In");
  if (privateSessionExpiresIn !== null) {
    schedulePrivateLock(Number(privateSessionExpiresIn));
  }
  if (!response.ok) {
    const message = data.error || `Request failed (${response.status}).`;
    if (
      response.status === 401
      && (url.startsWith("/api/private/") || /^\/api\/notes\/\d+/.test(url))
    ) {
      privateSessionActive = false;
      clearTimeout(privateLockTimer);
      notes = notes.filter((note) => !note.is_private);
      noteTotal = notes.length;
      if (view === "private") {
        notes = [];
        noteTotal = 0;
        setView("all");
        openSecurityDialog("unlock");
      } else if (view === "archive" || view === "trash") {
        setView(view);
      }
    }
    const error = new Error(message);
    error.code = data.code;
    error.status = response.status;
    throw error;
  }
  return data;
}

function showToast(message, isError = false) {
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), 3200);
}

async function exportNotesBackup() {
  const button = document.querySelector("#export-notes");
  button.disabled = true;
  try {
    let response = await fetch("/api/notes/export");
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      if (response.status === 401 && data.code === "private_notes_locked") {
        const status = await api("/api/security/status");
        if (!status.unlocked) {
          pendingNotesExport = true;
          openSecurityDialog(status.configured ? "unlock" : "setup");
          showToast("Unlock private notes to include them in the backup.");
          return;
        }
        response = await fetch("/api/notes/export");
      } else {
        throw new Error(data.error || `Export failed (${response.status}).`);
      }
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || `Export failed (${response.status}).`);
    }
    const backup = await response.json();
    if (!backup || !Array.isArray(backup.notes)) {
      throw new Error("The backup response did not contain a notes list.");
    }
    const blob = new Blob([JSON.stringify(backup, null, 2)], {
      type: "application/json",
    });
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = "quick_notes_backup.json";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
    showToast(
      backup.notes.length
        ? `Backup exported: ${backup.notes.length} note${backup.notes.length === 1 ? "" : "s"}.`
        : "Empty backup exported; no notes were found.",
    );
  } catch (error) {
    showToast(`Could not export notes: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
}

async function importNotesBackup(backup) {
  const button = document.querySelector("#import-notes");
  button.disabled = true;
  try {
    const result = await api("/api/notes/import", {
      method: "POST",
      body: JSON.stringify(backup),
    });
    showToast(
      `Restore complete: ${result.imported} imported, ${result.skipped} duplicate${result.skipped === 1 ? "" : "s"} skipped.`,
    );
    await refreshCurrentView();
  } catch (error) {
    if (error.code === "private_notes_locked") {
      const status = await api("/api/security/status");
      if (!status.unlocked) {
        pendingNotesImport = backup;
        openSecurityDialog(status.configured ? "unlock" : "setup");
        showToast("Unlock private notes to restore private notes.");
        return;
      }
    }
    showToast(`Could not import notes: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
}

async function selectNotesBackup(event) {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  if (file.size > 5 * 1024 * 1024) {
    showToast("Backup files must be 5 MB or smaller.", true);
    return;
  }

  try {
    const backup = JSON.parse(await file.text());
    const preview = await api("/api/notes/import/preview", {
      method: "POST",
      body: JSON.stringify(backup),
    });
    const message = [
      `Backup preview: ${preview.will_import} note${preview.will_import === 1 ? "" : "s"} will be imported.`,
      `${preview.duplicates} duplicate${preview.duplicates === 1 ? "" : "s"} will be skipped.`,
      `${preview.reminders} reminder${preview.reminders === 1 ? "" : "s"} will be restored.`,
      preview.private_notes
        ? `${preview.private_notes} private note${preview.private_notes === 1 ? "" : "s"} require private-note unlock.`
        : "",
      "Continue?",
    ].filter(Boolean).join("\n");
    if (!window.confirm(message)) {
      showToast("Import cancelled.");
      return;
    }
    await importNotesBackup(backup);
  } catch (error) {
    showToast(`Could not validate backup: ${error.message}`, true);
  }
}

async function refreshCurrentView() {
  if (document.hidden) return;
  if (view === "private" && !privateSessionActive) return;
  if (view === "reminders") await loadReminders();
  else await loadNotes();
  await loadReminderBadge();
  await checkDueReminders();
}

async function initializeApplication() {
  try {
    const csrfResponse = await fetch("/api/csrf-token");
    if (!csrfResponse.ok) {
      throw new Error(`Could not start a secure session (${csrfResponse.status}).`);
    }
    csrfToken = (await csrfResponse.json()).csrf_token;
    setView("home");
    await loadReminderBadge();
    await checkDueReminders();
    syncTimer = window.setInterval(refreshCurrentView, 15000);
  } catch (error) {
    showToast(error.message, true);
  }
}

function updateThemeToggle(isDark) {
  const label = isDark ? "Switch to light mode" : "Switch to dark mode";
  themeToggle.textContent = isDark ? "☀️" : "🌙";
  themeToggle.setAttribute("aria-label", label);
  themeToggle.setAttribute("aria-pressed", String(isDark));
  themeToggle.title = label;
  themeColorMeta.content = isDark ? "#151827" : "#f6f7ff";
}

function applyTheme(isDark, persist = false) {
  document.body.classList.toggle("dark", isDark);
  updateThemeToggle(isDark);
  if (persist) {
    try {
      localStorage.setItem("quick-note-theme", isDark ? "dark" : "light");
    } catch (error) {
      showToast(`Theme changed, but the preference could not be saved: ${error.message}`, true);
    }
  }
}

let savedDarkMode = false;
try {
  savedDarkMode = localStorage.getItem("quick-note-theme") === "dark";
} catch (error) {
  showToast(`Could not load the saved theme preference: ${error.message}`, true);
}
applyTheme(savedDarkMode);

themeToggle.addEventListener("click", () => {
  const isDark = !document.body.classList.contains("dark");
  document.body.classList.add("theme-transition");
  applyTheme(isDark, true);
  setTimeout(() => document.body.classList.remove("theme-transition"), 240);
});

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function localDateString(date = new Date()) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function schedulePrivateLock(expiresIn) {
  clearTimeout(privateLockTimer);
  if (!expiresIn) return;
  privateLockTimer = setTimeout(async () => {
    try {
      await api("/api/security/lock", { method: "POST" });
      privateSessionActive = false;
      notes = [];
      noteTotal = 0;
      if (view === "private") {
        setView("all");
        showToast("Private notes locked.");
      } else if (view === "archive" || view === "trash") {
        setView(view);
        showToast("Private notes locked.");
      }
    } catch (error) {
      showToast(error.message, true);
    }
  }, expiresIn * 1000);
}

function setView(nextView) {
  view = nextView;
  const isReminders = view === "reminders";
  document.querySelector("#notes-page").hidden = isReminders;
  document.querySelector("#reminders-page").hidden = !isReminders;
  document.querySelector("#notes-toolbar").hidden =
    isReminders || (view === "private" && !privateSessionActive);
  document.querySelector("#home-summary").hidden = view !== "home";
  document.querySelector("#change-password").hidden =
    view !== "private" || !privateSessionActive;
  document.querySelector("#private-lock").hidden =
    !privateSessionActive || !["private", "archive", "trash"].includes(view);
  document.querySelector("#clear-trash").hidden = view !== "trash";
  document.querySelector("#create-note").hidden =
    view === "trash" || (view === "private" && !privateSessionActive);
  document.querySelector("#create-note").textContent =
    view === "private" ? "＋ New private note" : "＋ New note";
  document.querySelectorAll(".nav-link").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === view);
  });
  if (isReminders) loadReminders();
  else if (view === "private" && !privateSessionActive) renderNotes();
  else loadNotes();
}

async function navigateToView(nextView) {
  try {
    if (nextView === "private") {
      const status = await api("/api/security/status");
      privateSessionActive = status.unlocked;
      notes = [];
      noteTotal = 0;
      setView("private");
      if (!status.configured) {
        renderNotes();
        openSecurityDialog("setup");
      } else if (!status.unlocked) {
        schedulePrivateLock(0);
        renderNotes();
        openSecurityDialog("unlock");
      } else {
        schedulePrivateLock(status.expires_in);
      }
      return;
    }
    if (
      privateSessionActive
      && !["archive", "trash"].includes(nextView)
      && ["private", "archive", "trash"].includes(view)
    ) {
      await api("/api/security/lock", { method: "POST" });
      schedulePrivateLock(0);
      privateSessionActive = false;
      notes = [];
    }
    setView(nextView);
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderNotes() {
  const pageTitles = {
    home: "Home",
    all: "All Notes",
    favorites: "Favorites",
    pinned: "Pinned Notes",
    private: "Private Notes",
    archive: "Archive",
    trash: "Trash",
  };
  const sectionTitles = {
    home: "Recent notes",
    all: "All notes",
    favorites: "Favorite notes",
    pinned: "Pinned notes",
    private: "Private notes",
    archive: "Archived notes",
    trash: "Trashed notes",
  };
  document.querySelector("#page-title").textContent = pageTitles[view];
  document.querySelector("#notes-heading").textContent = sectionTitles[view];
  document.querySelector("#result-count").textContent = view === "home"
    ? `${notes.length} of ${noteTotal} notes`
    : `${noteTotal} shown`;
  document.querySelector("#home-note-count").textContent = String(noteTotal);
  document.querySelector("#home-favorite-count").textContent = String(homeStats.favorites);
  document.querySelector("#home-pinned-count").textContent = String(homeStats.pinned);
  document.querySelector("#home-reminder-count").textContent = String(homeStats.pendingReminders);
  notesGrid.replaceChildren();

  if (!notes.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    const heading = document.createElement("strong");
    heading.textContent = {
      home: "No notes yet",
      all: "No notes yet",
      favorites: "No favorite notes yet",
      pinned: "No pinned notes yet",
      private: "No private notes yet",
      archive: "No archived notes",
      trash: "Trash is empty",
    }[view];
    const message = document.createElement("p");
    const hasFilters = Boolean(
      document.querySelector("#note-search").value
      || document.querySelector("#category-filter").value
      || document.querySelector("#priority-filter").value,
    );
    message.textContent = hasFilters
      ? "No notes match your search and filters."
      : view === "private"
      ? "Create a private note and it will appear here."
      : view === "favorites"
      ? "Mark a note as a favorite and it will appear here."
      : view === "pinned"
        ? "Pin a note and it will appear here, ready for a reminder."
        : view === "archive"
          ? "Archived notes will appear here."
          : view === "trash"
            ? "Deleted notes will appear here until you restore or permanently delete them."
        : "Create a note and it will appear here.";
    empty.append(heading, message);
    if (
      !hasFilters
      && (
        ["home", "all", "favorites", "pinned"].includes(view)
        || (view === "private" && privateSessionActive)
      )
    ) {
      const createButton = document.createElement("button");
      createButton.type = "button";
      createButton.className = "primary-button empty-create";
      createButton.textContent = "Create a note";
      createButton.addEventListener("click", () => openNoteDialog());
      empty.append(createButton);
    }
    notesGrid.append(empty);
    return;
  }

  for (const note of notes) {
    const card = document.createElement("article");
    card.className = "note-card";
    const id = Number(note.id);
    card.innerHTML = `
      <div class="note-head">
        <h3>${escapeHtml(note.title)}</h3>
        <button type="button" class="star-button${note.is_favorite ? " is-favorite" : ""}"
          data-action="favorite" data-id="${id}" aria-pressed="${note.is_favorite}"
          aria-label="${note.is_favorite ? "Remove from" : "Add to"} favorites" title="${note.is_favorite ? "Remove from" : "Add to"} favorites">★</button>
      </div>
      <p class="note-content">${escapeHtml(note.content)}</p>
      <div class="badges">${note.is_pinned ? '<span class="badge pin-badge">Pinned</span>' : '<span class="badge">Not pinned</span>'}</div>
      <div class="note-footer">
        <time datetime="${escapeHtml(note.created_at)}">${escapeHtml(note.created_at)}</time>
        <div class="note-actions">
          <button type="button" data-action="edit" data-id="${id}">Edit</button>
          <button type="button" data-action="privacy" data-id="${id}">${note.is_private ? "Make public" : "Make private"}</button>
          <button type="button" data-action="pin" data-id="${id}">${note.is_pinned ? "Unpin" : "Pin"}</button>
          ${view === "archive"
            ? `<button type="button" data-action="unarchive" data-id="${id}">Unarchive</button>
               <button type="button" data-action="trash" data-id="${id}">Move to Trash</button>`
            : view === "trash"
              ? `<button type="button" data-action="restore" data-id="${id}">Restore</button>
                 <button type="button" data-action="permanent-delete" data-id="${id}">Delete forever</button>`
              : `<button type="button" data-action="archive" data-id="${id}">Archive</button>
                 <button type="button" data-action="trash" data-id="${id}">Delete</button>
                 ${!note.is_private && !note.is_archived && !note.is_deleted ? `<button type="button" data-action="remind" data-id="${id}">Set reminder</button>` : ""}`}
        </div>
      </div>`;
    notesGrid.append(card);
  }
}

async function loadNotes() {
  const loadSequence = ++notesLoadSequence;
  notesGrid.innerHTML = '<div class="empty-state"><p>Loading notes...</p></div>';
  try {
    const params = new URLSearchParams({ sort: "newest" });
    const noteView = ["favorites", "pinned", "archive", "trash"].includes(view) ? view : "all";
    params.set("view", noteView);
    const search = document.querySelector("#note-search").value.trim();
    const category = document.querySelector("#category-filter").value;
    const priority = document.querySelector("#priority-filter").value;
    if (search) params.set("search", search);
    if (category) params.set("category", category);
    if (priority) params.set("priority", priority);

    if (view === "private") {
      const privateData = await api(`/api/private/notes?${params}`);
      if (loadSequence !== notesLoadSequence) return;
      notes = privateData.notes;
    } else {
      const publicData = await api(`/api/notes?${params}`);
      let privateNotes = [];
      if (privateSessionActive && ["archive", "trash"].includes(view)) {
        try {
          const privateData = await api(`/api/private/notes?${params}`);
          privateNotes = privateData.notes;
        } catch (error) {
          if (!error.message.includes("Unlock private notes")) throw error;
          privateSessionActive = false;
          showToast("Private notes locked. Only public notes are shown.", true);
        }
      }
      if (loadSequence !== notesLoadSequence) return;
      notes = [...publicData.notes, ...privateNotes];
    }
    noteTotal = notes.length;
    if (view === "home") {
      const pending = await api("/api/reminders?status=Pending");
      if (loadSequence !== notesLoadSequence) return;
      homeStats = {
        favorites: notes.filter((note) => note.is_favorite).length,
        pinned: notes.filter((note) => note.is_pinned).length,
        pendingReminders: pending.reminders.length,
      };
      notes = notes.slice(0, 3);
    }
    renderNotes();
  } catch (error) {
    if (loadSequence !== notesLoadSequence) return;
    notesGrid.replaceChildren();
    if (view === "private" && error.message === "Unlock private notes to continue.") {
      notes = [];
      noteTotal = 0;
      privateSessionActive = false;
      schedulePrivateLock(0);
      setView("all");
      openSecurityDialog("unlock");
      return;
    }
    showToast(error.message, true);
  }
}

function addSecurityPasswordField(name, labelText, autocomplete) {
  const label = document.createElement("label");
  label.className = "field-label";
  label.htmlFor = `security-${name}`;
  label.textContent = labelText;

  const row = document.createElement("div");
  row.className = "security-password-row";
  const input = document.createElement("input");
  input.id = `security-${name}`;
  input.name = name;
  input.type = "password";
  input.autocomplete = autocomplete;
  input.required = true;
  if (name !== "current_password") input.minLength = 8;

  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "secondary-button";
  toggle.textContent = "Show";
  toggle.setAttribute("aria-label", `Show ${labelText.toLowerCase()}`);
  toggle.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    toggle.textContent = show ? "Hide" : "Show";
    toggle.setAttribute("aria-label", `${show ? "Hide" : "Show"} ${labelText.toLowerCase()}`);
  });
  row.append(input, toggle);
  const field = document.createElement("div");
  field.append(label, row);
  document.querySelector("#security-fields").append(field);
}

function openSecurityDialog(mode) {
  securityMode = mode;
  const titles = {
    setup: "Create a security password",
    unlock: "Unlock private notes",
    change: "Change security password",
  };
  const actions = { setup: "Create password", unlock: "Unlock", change: "Change password" };
  document.querySelector("#security-dialog-title").textContent = titles[mode];
  document.querySelector("#security-submit").textContent = actions[mode];
  document.querySelector("#security-fields").replaceChildren();
  document.querySelector("#security-error").hidden = true;
  securityForm.reset();
  if (mode === "change") {
    addSecurityPasswordField("current_password", "Current password", "current-password");
  }
  if (mode !== "unlock") {
    addSecurityPasswordField("new_password", "New password", "new-password");
    addSecurityPasswordField("confirm_password", "Confirm password", "new-password");
  } else {
    addSecurityPasswordField("password", "Security password", "current-password");
  }
  securityDialog.showModal();
  document.querySelector("#security-fields input")?.focus();
}

async function updateNotePrivacy(noteId, isPrivate) {
  await api(`/api/notes/${noteId}/privacy`, {
    method: "PATCH",
    body: JSON.stringify({ is_private: isPrivate }),
  });
  showToast(isPrivate ? "Note moved to Private Notes." : "Note made public.");
  if (isPrivate) privateSessionActive = true;
  await loadNotes();
}

function openNoteDialog(note = null) {
  editingNoteData = note;
  editingPrivateNote = note ? note.is_private : view === "private";
  noteForm.reset();
  document.querySelector("#note-id").value = note ? String(note.id) : "";
  document.querySelector("#dialog-title").textContent = note ? "Edit note" : "Create a note";
  document.querySelector("#note-title").value = note ? note.title : "";
  document.querySelector("#note-content").value = note ? note.content : "";
  document.querySelector("#note-pinned").checked = note ? note.is_pinned : true;
  noteDialog.showModal();
  document.querySelector("#note-title").focus();
}

async function loadReminderBadge() {
  try {
    const data = await api("/api/reminders?status=Pending");
    const badge = document.querySelector("#pending-badge");
    badge.textContent = String(data.reminders.length);
    badge.hidden = data.reminders.length === 0;
  } catch (error) {
    showToast(error.message, true);
  }
}

function reminderGroup(reminder) {
  if (reminder.status === "Completed") return "completed";
  const now = new Date();
  const today = localDateString(now);
  if (reminder.reminder_date < today) return "overdue";
  if (reminder.reminder_date === today) {
    const currentTime = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    return reminder.reminder_time < currentTime ? "overdue" : "today";
  }
  return "upcoming";
}

function reminderStatusLabel(reminder) {
  return {
    upcoming: "Upcoming",
    today: "Due Today",
    overdue: "Overdue",
    completed: "Completed",
  }[reminderGroup(reminder)];
}

function formatReminderDate(reminder) {
  return new Date(`${reminder.reminder_date}T${reminder.reminder_time}`).toLocaleString(undefined, {
    weekday: "short", month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit",
  });
}

function renderReminders() {
  const dateFilter = document.querySelector("#reminder-date-filter").value;
  const statusFilter = document.querySelector("#reminder-status-filter").value;
  const visible = reminders.filter((reminder) =>
    (!dateFilter || reminder.reminder_date === dateFilter)
    && (!statusFilter || reminder.status === statusFilter));
  const groups = [
    ["today", "Today's reminders"],
    ["upcoming", "Upcoming reminders"],
    ["overdue", "Overdue reminders"],
    ["completed", "Completed reminders"],
  ];
  reminderSections.replaceChildren();

  for (const [group, label] of groups) {
    const section = document.createElement("section");
    section.className = `reminder-group reminder-group-${group}`;
    const heading = document.createElement("h2");
    heading.innerHTML = `${label}<span>${visible.filter((reminder) => reminderGroup(reminder) === group).length}</span>`;
    const grid = document.createElement("div");
    grid.className = "reminder-grid";
    const groupReminders = visible.filter((reminder) => reminderGroup(reminder) === group);

    if (!groupReminders.length) {
      const empty = document.createElement("p");
      empty.className = "reminder-empty";
      empty.textContent = "No reminders in this section.";
      grid.append(empty);
    } else {
      for (const reminder of groupReminders) {
        const card = document.createElement("article");
        card.className = `reminder-card status-${group}`;
        const id = Number(reminder.id);
        const actions = reminder.status === "Pending"
          ? `<button type="button" data-reminder-action="complete" data-id="${id}">Mark complete</button>
             <button type="button" data-reminder-action="edit" data-id="${id}">Edit</button>`
          : `<button type="button" data-reminder-action="edit" data-id="${id}">Edit</button>`;
        card.innerHTML = `
          <div class="reminder-card-top">
            <span class="reminder-status status-pill">${reminderStatusLabel(reminder)}</span>
            <button type="button" class="delete-reminder" data-reminder-action="delete" data-id="${id}" aria-label="Delete reminder">×</button>
          </div>
          <h3>${escapeHtml(reminder.note_title)}</h3>
          <p class="reminder-description">${escapeHtml(reminder.reminder_description)}</p>
          <p class="reminder-date"><span aria-hidden="true">◷</span> ${escapeHtml(formatReminderDate(reminder))}</p>
          <div class="reminder-actions">${actions}</div>`;
        grid.append(card);
      }
    }
    section.append(heading, grid);
    reminderSections.append(section);
  }
}

async function loadReminders() {
  reminderSections.innerHTML = '<p class="reminders-loading">Loading reminders...</p>';
  try {
    const params = new URLSearchParams();
    const status = document.querySelector("#reminder-status-filter").value;
    const date = document.querySelector("#reminder-date-filter").value;
    if (status) params.set("status", status);
    if (date) params.set("date", date);
    const query = params.toString();
    const data = await api(`/api/reminders${query ? `?${query}` : ""}`);
    reminders = data.reminders;
    renderReminders();
    await loadReminderBadge();
  } catch (error) {
    reminderSections.replaceChildren();
    showToast(error.message, true);
  }
}

async function openReminderDialog(reminder = null, noteId = null) {
  try {
    const activeNotes = await api("/api/notes?view=all");
    const availableNotes = activeNotes.notes;
    if (!availableNotes.length) {
      showToast("Create a pinned note before setting a reminder.", true);
      return;
    }

    const noteSelect = document.querySelector("#reminder-note");
    noteSelect.replaceChildren();
    for (const note of availableNotes) {
      const option = document.createElement("option");
      option.value = String(note.id);
      option.textContent = note.title;
      noteSelect.append(option);
    }
    reminderForm.reset();
    document.querySelector("#reminder-id").value = reminder ? String(reminder.id) : "";
    document.querySelector("#reminder-dialog-title").textContent = reminder ? "Edit reminder" : "Set a reminder";
    noteSelect.value = String(reminder ? reminder.note_id : noteId || availableNotes[0].id);
    document.querySelector("#reminder-description").value = reminder ? reminder.reminder_description : "";
    const dateInput = document.querySelector("#reminder-date");
    const timeInput = document.querySelector("#reminder-time");
    dateInput.value = reminder ? reminder.reminder_date : "";
    timeInput.value = reminder ? reminder.reminder_time : "";
    dateInput.min = localDateString();
    if (dateInput.value === dateInput.min) {
      const now = new Date();
      timeInput.min = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    } else {
      timeInput.min = "";
    }
    reminderDialog.showModal();
  } catch (error) {
    showToast(error.message, true);
  }
}

function showReminderNotification(reminder) {
  const stack = document.querySelector("#notification-stack");
  const notice = document.createElement("article");
  notice.className = "reminder-notification";
  const title = document.createElement("strong");
  title.textContent = `Reminder: ${reminder.note_title}`;
  const description = document.createElement("p");
  description.textContent = reminder.reminder_description;
  const date = document.createElement("span");
  date.textContent = formatReminderDate(reminder);
  const dismiss = document.createElement("button");
  dismiss.type = "button";
  dismiss.setAttribute("aria-label", "Dismiss reminder notification");
  dismiss.textContent = "×";
  dismiss.addEventListener("click", () => notice.remove());
  notice.append(dismiss, title, description, date);
  stack.append(notice);
  setTimeout(() => notice.remove(), 12000);

  if ("Notification" in window && Notification.permission === "granted") {
    try {
      const browserNotice = new Notification(`Reminder: ${reminder.note_title}`, {
        body: `${reminder.reminder_description} · ${formatReminderDate(reminder)}`,
        tag: `quick-note-reminder-${reminder.id}`,
      });
      browserNotice.onclick = () => window.focus();
    } catch (error) {
      showToast(`In-app reminder shown; browser notification failed: ${error.message}`, true);
    }
  }
}

async function checkDueReminders() {
  try {
    const data = await api("/api/reminders/due");
    data.reminders.forEach(showReminderNotification);
    if (data.reminders.length) {
      await loadReminderBadge();
      if (view === "reminders") await loadReminders();
    }
  } catch (error) {
    showToast(error.message, true);
  }
}

document.querySelector("#create-note").addEventListener("click", () => openNoteDialog());
document.querySelector("#close-dialog").addEventListener("click", () => noteDialog.close());
document.querySelector("#cancel-dialog").addEventListener("click", () => noteDialog.close());
noteDialog.addEventListener("click", (event) => {
  if (event.target === noteDialog) noteDialog.close();
});

noteForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = document.querySelector("#note-id").value;
  const isPrivateNote = editingPrivateNote;
  const payload = {
    title: document.querySelector("#note-title").value,
    content: document.querySelector("#note-content").value,
    is_pinned: document.querySelector("#note-pinned").checked,
    ...(editingNoteData
      ? {
          category: editingNoteData.category,
          priority: editingNoteData.priority,
          is_favorite: editingNoteData.is_favorite,
        }
      : {}),
  };
  try {
    const url = isPrivateNote
      ? (id ? `/api/private/notes/${id}` : "/api/private/notes")
      : (id ? `/api/notes/${id}` : "/api/notes");
    await api(url, {
      method: id ? "PUT" : "POST",
      body: JSON.stringify(payload),
    });
    noteDialog.close();
    showToast(isPrivateNote
      ? (id ? "Private note updated." : "Private note created.")
      : (id ? "Note updated." : "Note created."));
    await loadNotes();
  } catch (error) {
    showToast(error.message, true);
  }
});

notesGrid.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const note = notes.find((item) => item.id === Number(button.dataset.id));
  if (!note) return;
  if (button.dataset.action === "edit") {
    openNoteDialog(note);
  } else if (button.dataset.action === "remind") {
    await openReminderDialog(null, note.id);
  } else if (button.dataset.action === "privacy") {
    try {
      if (!note.is_private) {
        const status = await api("/api/security/status");
        if (!status.configured || !status.unlocked) {
          pendingPrivacyNoteId = note.id;
          openSecurityDialog(status.configured ? "unlock" : "setup");
          return;
        }
        schedulePrivateLock(status.expires_in);
      }
      await updateNotePrivacy(note.id, !note.is_private);
    } catch (error) {
      showToast(error.message, true);
    }
  } else if (button.dataset.action === "archive"
      || button.dataset.action === "unarchive"
      || button.dataset.action === "trash"
      || button.dataset.action === "restore"
      || button.dataset.action === "favorite"
      || button.dataset.action === "pin") {
    const action = button.dataset.action;
    if (action === "trash" && !window.confirm(`Move "${note.title}" to Trash?`)) return;
    const updates = {
      archive: { is_archived: true },
      unarchive: { is_archived: false },
      trash: { is_deleted: true },
      restore: { is_deleted: false },
    };
    const isFavorite = action === "favorite";
    const field = isFavorite ? "is_favorite" : "is_pinned";
    const payload = updates[action] || { [field]: !note[field] };
    try {
      await api(`/api/notes/${note.id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      if (action === "archive") showToast("Note archived.");
      else if (action === "unarchive") showToast("Note unarchived.");
      else if (action === "trash") showToast("Note moved to Trash.");
      else if (action === "restore") showToast("Note restored.");
      else showToast(isFavorite
        ? (payload[field] ? "Added to favorites." : "Removed from favorites.")
        : (payload[field] ? "Note pinned." : "Note unpinned."));
      await loadNotes();
    } catch (error) {
      showToast(error.message, true);
    }
  } else if (button.dataset.action === "permanent-delete") {
    if (!window.confirm(`Permanently delete "${note.title}"? This cannot be undone.`)) return;
    try {
      await api(`/api/notes/${note.id}/permanent`, { method: "DELETE" });
      showToast("Note permanently deleted.");
      await loadNotes();
    } catch (error) {
      showToast(error.message, true);
    }
  } else if (button.dataset.action === "delete") {
    if (!window.confirm(`Move "${note.title}" to trash?`)) return;
    try {
      await api(`/api/private/notes/${note.id}`, { method: "DELETE" });
      showToast("Private note moved to trash.");
      await loadNotes();
    } catch (error) {
      showToast(error.message, true);
    }
  }
});

document.querySelector("#note-search").addEventListener("input", () => {
  clearTimeout(noteSearchTimer);
  noteSearchTimer = setTimeout(loadNotes, 250);
});
document.querySelector("#category-filter").addEventListener("change", loadNotes);
document.querySelector("#priority-filter").addEventListener("change", loadNotes);
document.querySelector("#clear-note-filters").addEventListener("click", () => {
  document.querySelector("#note-search").value = "";
  document.querySelector("#category-filter").value = "";
  document.querySelector("#priority-filter").value = "";
  loadNotes();
});
document.querySelector("#clear-trash").addEventListener("click", async () => {
  if (!window.confirm("Permanently delete every note in Trash? This cannot be undone.")) return;
  try {
    const publicResult = await api("/api/notes/trash", { method: "DELETE" });
    let deleted = publicResult.deleted;
    if (privateSessionActive) {
      const privateResult = await api("/api/private/notes/trash", { method: "DELETE" });
      deleted += privateResult.deleted;
    }
    showToast(`${deleted} note${deleted === 1 ? "" : "s"} permanently deleted.`);
    await loadNotes();
  } catch (error) {
    showToast(error.message, true);
  }
});

document.querySelector("#close-reminder-dialog").addEventListener("click", () => reminderDialog.close());
document.querySelector("#cancel-reminder-dialog").addEventListener("click", () => reminderDialog.close());
reminderDialog.addEventListener("click", (event) => {
  if (event.target === reminderDialog) reminderDialog.close();
});
document.querySelector("#reminder-date").addEventListener("change", () => {
  const dateInput = document.querySelector("#reminder-date");
  const timeInput = document.querySelector("#reminder-time");
  dateInput.min = localDateString();
  if (dateInput.value === dateInput.min) {
    const now = new Date();
    timeInput.min = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  } else {
    timeInput.min = "";
  }
});
document.querySelector("#create-reminder").addEventListener("click", () => openReminderDialog());

reminderForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = document.querySelector("#reminder-id").value;
  const payload = {
    note_id: Number(document.querySelector("#reminder-note").value),
    reminder_description: document.querySelector("#reminder-description").value,
    reminder_date: document.querySelector("#reminder-date").value,
    reminder_time: document.querySelector("#reminder-time").value,
  };
  try {
    await api(id ? `/api/reminders/${id}` : "/api/reminders", {
      method: id ? "PUT" : "POST",
      body: JSON.stringify(payload),
    });
    reminderDialog.close();
    showToast(id ? "Reminder updated." : "Reminder saved.");
    await loadReminderBadge();
    if (view === "reminders") await loadReminders();
  } catch (error) {
    showToast(error.message, true);
  }
});

reminderSections.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-reminder-action]");
  if (!button) return;
  const reminder = reminders.find((item) => item.id === Number(button.dataset.id));
  if (!reminder) return;
  try {
    const action = button.dataset.reminderAction;
    if (action === "edit") {
      await openReminderDialog(reminder);
    } else if (action === "complete") {
      await api(`/api/reminders/${reminder.id}/complete`, { method: "PATCH" });
      showToast("Reminder marked complete.");
      await loadReminders();
    } else if (action === "delete" && window.confirm("Delete this reminder?")) {
      await api(`/api/reminders/${reminder.id}`, { method: "DELETE" });
      showToast("Reminder deleted.");
      await loadReminders();
    }
  } catch (error) {
    showToast(error.message, true);
  }
});

document.querySelector("#reminder-date-filter").addEventListener("change", loadReminders);
document.querySelector("#reminder-status-filter").addEventListener("change", loadReminders);
document.querySelector("#clear-reminder-filters").addEventListener("click", () => {
  document.querySelector("#reminder-date-filter").value = "";
  document.querySelector("#reminder-status-filter").value = "";
  loadReminders();
});

document.querySelector("#notification-permission").addEventListener("click", async () => {
  if (!("Notification" in window)) {
    showToast("Browser notifications are unavailable; in-app alerts will still work.", true);
    return;
  }
  try {
    const permission = await Notification.requestPermission();
    showToast(permission === "granted"
      ? "Browser notifications enabled."
      : "Permission not granted. In-app alerts will still work.", permission === "denied");
  } catch (error) {
    showToast(`Could not request notification permission: ${error.message}`, true);
  }
});

document.querySelector("#primary-nav").addEventListener("click", (event) => {
  const button = event.target.closest(".nav-link");
  if (button?.dataset.view) navigateToView(button.dataset.view);
});
document.querySelector("#export-notes").addEventListener("click", exportNotesBackup);
document.querySelector("#import-notes").addEventListener("click", () => {
  document.querySelector("#import-notes-file").click();
});
document.querySelector("#import-notes-file").addEventListener("change", selectNotesBackup);

securityForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = new FormData(securityForm);
  const error = document.querySelector("#security-error");
  error.hidden = true;
  let url;
  let payload;
  if (securityMode === "unlock") {
    url = "/api/security/verify";
    payload = { password: values.get("password") };
  } else {
    const newPassword = values.get("new_password");
    if (newPassword !== values.get("confirm_password")) {
      error.textContent = "Passwords do not match.";
      error.hidden = false;
      return;
    }
    if (securityMode === "setup") {
      url = "/api/security/password";
      payload = { password: newPassword, confirm_password: values.get("confirm_password") };
    } else {
      url = "/api/security/password/change";
      payload = {
        current_password: values.get("current_password"),
        new_password: newPassword,
        confirm_password: values.get("confirm_password"),
      };
    }
  }
  try {
    const result = await api(url, { method: "POST", body: JSON.stringify(payload) });
    const exportAfterUnlock = pendingNotesExport;
    pendingNotesExport = false;
    const importAfterUnlock = pendingNotesImport;
    pendingNotesImport = null;
    privateSessionActive = true;
    if (result.expires_in) schedulePrivateLock(result.expires_in);
    securityDialog.close();
    securityForm.reset();
    setView(view);
    showToast(securityMode === "change" ? "Security password changed." : "Private notes unlocked.");
    if (pendingPrivacyNoteId !== null) {
      const noteId = pendingPrivacyNoteId;
      pendingPrivacyNoteId = null;
      await updateNotePrivacy(noteId, true);
    }
    if (exportAfterUnlock) await exportNotesBackup();
    if (importAfterUnlock) await importNotesBackup(importAfterUnlock);
  } catch (requestError) {
    error.textContent = requestError.message;
    error.hidden = false;
  }
});

document.querySelector("#close-security-dialog").addEventListener("click", () => {
  securityDialog.close();
  if (securityMode !== "change") {
    pendingPrivacyNoteId = null;
    if (view === "private") setView("all");
  }
});
document.querySelector("#cancel-security-dialog").addEventListener("click", () => {
  securityDialog.close();
  if (securityMode !== "change") {
    pendingPrivacyNoteId = null;
    if (view === "private") setView("all");
  }
});
securityDialog.addEventListener("click", (event) => {
  if (event.target === securityDialog) {
    securityDialog.close();
    if (securityMode !== "change") {
      pendingPrivacyNoteId = null;
      if (view === "private") setView("all");
    }
  }
});
securityDialog.addEventListener("close", () => {
  securityForm.reset();
  pendingNotesExport = false;
  pendingNotesImport = null;
});
securityDialog.addEventListener("cancel", (event) => {
  if (securityMode !== "change") {
    event.preventDefault();
    securityDialog.close();
    pendingPrivacyNoteId = null;
    if (view === "private") setView("all");
  }
});

document.querySelector("#private-lock").addEventListener("click", async () => {
  try {
    await api("/api/security/lock", { method: "POST" });
    schedulePrivateLock(0);
    privateSessionActive = false;
    notes = [];
    showToast("Private notes locked.");
    if (view === "private") setView("all");
    else setView(view);
  } catch (error) {
    showToast(error.message, true);
  }
});
document.querySelector("#change-password").addEventListener("click", () => {
  openSecurityDialog("change");
});

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshCurrentView();
});

initializeApplication();
