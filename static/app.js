const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => document.querySelectorAll(selector);

function status(id, text, isError = false) {
  const el = $(id);
  el.textContent = text;
  el.classList.toggle("error", isError);
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `Something went wrong (${response.status}).`);
  }
  return data;
}

const postJson = (path, body) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

async function copy(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const box = document.createElement("textarea");
  box.value = text;
  box.readOnly = true;
  box.style.position = "fixed";
  box.style.opacity = "0";
  document.body.append(box);
  box.select();
  box.setSelectionRange(0, text.length);
  const ok = document.execCommand("copy");
  box.remove();
  if (!ok) throw new Error("copy failed");
}

async function busy(button, statusId, working, task) {
  button.disabled = true;
  status(statusId, working);
  try {
    await task();
  } catch (error) {
    status(statusId, error.message || String(error), true);
  } finally {
    button.disabled = false;
  }
}

function showOptions(options, contact) {
  const box = $("#options");
  box.innerHTML = "";
  if (!options || !options.length) return;
  const labels = ["A", "B", "C"];
  options.forEach((text, i) => {
    const div = document.createElement("div");
    div.className = "option";
    const line = document.createElement("div");
    const label = document.createElement("strong");
    label.textContent = `${labels[i] || i + 1})`;
    line.append(label, ` ${text}`);
    div.append(line);
    const btn = document.createElement("button");
    btn.className = "button";
    btn.textContent = "Copy";
    btn.onclick = async () => {
      try {
        await copy(text);
        btn.textContent = "Copied \u2713";
        setTimeout(() => (btn.textContent = "Copy"), 1500);
      } catch {
        status("#reply-status", "Couldn't copy. Select the text and copy it manually.", true);
      }
    };
    div.append(btn);
    box.append(div);
  });
  status("#reply-status", contact ? `Replies for ${contact}` : "");
  if (contact) loadContacts();
}

async function sendScreenImage(file) {
  const form = new FormData();
  form.append("file", file);
  form.append("style", "casual");
  const result = await api("/api/screen", { method: "POST", body: form });
  if (result.status === "need_name") {
    const name = prompt("Whose chat is this?");
    if (!name) throw new Error("Need a name to continue.");
    form.set("contact_name", name);
    form.set("confirm_new", "true");
    const again = await api("/api/screen", { method: "POST", body: form });
    showOptions(again.options, again.contact);
  } else if (result.status === "confirm_contact") {
    if (!confirm(`Is this ${result.contact}?`)) {
      const name = prompt("Enter the correct name:");
      if (!name) throw new Error("Need a name to continue.");
      form.set("contact_name", name);
      form.set("confirm_new", "true");
      const again = await api("/api/screen", { method: "POST", body: form });
      showOptions(again.options, again.contact);
    } else {
      form.set("confirm_new", "true");
      const again = await api("/api/screen", { method: "POST", body: form });
      showOptions(again.options, again.contact);
    }
  } else {
    showOptions(result.options, result.contact);
  }
}

// Screenshot of a conversation → full screen read that uses contact memory
$("#screenshot").addEventListener("change", async (event) => {
  const input = event.target;
  const file = input.files[0];
  if (!file) return;
  await busy($("#suggest"), "#reply-status", "Reading conversation…", async () => {
    await sendScreenImage(file);
  });
  input.value = "";
});

$("#suggest").addEventListener("click", () => {
  const message = $("#message").value.trim();
  if (!message) return status("#reply-status", "Paste a message first.", true);
  busy($("#suggest"), "#reply-status", "Thinking…", async () => {
    $("#options").innerHTML = "";
    const { options } = await postJson("/api/reply", { message, style: "casual" });
    showOptions(options);
  });
});

// Saved people
async function loadContacts() {
  try {
    const list = await api("/api/contacts");
    const container = $("#contacts");
    container.innerHTML = "";
    list.forEach((contact) => {
      const row = document.createElement("div");
      row.className = "contact-row";
      const nameBtn = document.createElement("button");
      nameBtn.textContent = contact.app ? `${contact.name} (${contact.app})` : contact.name;
      nameBtn.style.fontWeight = "500";
      const historyDiv = document.createElement("div");
      historyDiv.className = "history";
      historyDiv.hidden = true;
      nameBtn.onclick = async () => {
        if (!historyDiv.hidden) {
          historyDiv.hidden = true;
          return;
        }
        historyDiv.hidden = false;
        historyDiv.innerHTML = "<div style='color:var(--muted);'>Loading…</div>";
        try {
          const data = await api(`/api/contacts/${contact.id}/history`);
          historyDiv.innerHTML = "";
          if (!data.messages || !data.messages.length) {
            historyDiv.innerHTML = "<div style='color:var(--muted);'>Nothing saved yet.</div>";
            return;
          }
          data.messages.forEach((m) => {
            const msg = document.createElement("div");
            msg.className = "msg";
            const from = document.createElement("div");
            from.className = "from";
            from.textContent = m.from;
            const text = document.createElement("div");
            text.textContent = m.text;
            msg.append(from, text);
            historyDiv.append(msg);
          });
        } catch (err) {
          historyDiv.textContent = err.message;
        }
      };
      const forget = document.createElement("button");
      forget.textContent = "Forget";
      forget.onclick = async (e) => {
        e.stopPropagation();
        if (!window.confirm(`Delete everything saved for ${contact.name}?`)) return;
        try {
          await api(`/api/contacts/${contact.id}`, { method: "DELETE" });
          loadContacts();
        } catch (error) {
          status("#memory-status", error.message, true);
        }
      };
      row.append(nameBtn, forget);
      container.append(row, historyDiv);
    });
    if (!list.length) container.innerHTML = "<p class='hint'>No one saved yet.</p>";
    await loadOlder();
  } catch (error) {
    status("#memory-status", error.message, true);
  }
}
async function loadOlder() {
  const older = (await api("/api/contacts?archived=true")).filter((c) => c.archived);
  const box = $("#archived");
  box.innerHTML = "";
  $("#older").hidden = !older.length;
  older.forEach((contact) => {
    const row = document.createElement("div");
    row.className = "contact-row";
    const name = document.createElement("span");
    name.textContent = contact.app ? `${contact.name} (${contact.app})` : contact.name;
    const restore = document.createElement("button");
    restore.textContent = "Restore";
    restore.onclick = async () => {
      await api(`/api/contacts/${contact.id}/restore`, { method: "POST" });
      loadContacts();
    };
    const forget = document.createElement("button");
    forget.textContent = "Forget";
    forget.onclick = async () => {
      if (!window.confirm(`Delete everything saved for ${contact.name}?`)) return;
      await api(`/api/contacts/${contact.id}`, { method: "DELETE" });
      loadContacts();
    };
    row.append(name, restore, forget);
    box.append(row);
  });
}
loadContacts();

$("#mem-add").addEventListener("click", () => {
  const name = $("#mem-name").value.trim();
  const they = $("#mem-they").value.trim();
  const me = $("#mem-i").value.trim();
  if (!name) return status("#memory-status", "Enter a name first.", true);
  if (!they && !me) return status("#memory-status", "Add what they said or what you replied.", true);
  busy($("#mem-add"), "#memory-status", "Saving…", async () => {
    const result = await postJson("/api/memory/add", { name, they_said: they, i_said: me });
    status("#memory-status", `Saved for ${result.contact}.`);
    $("#mem-they").value = "";
    $("#mem-i").value = "";
    loadContacts();
  });
});

$("#recording").addEventListener("change", async (event) => {
  const input = event.target;
  const file = input.files[0];
  if (!file) return;
  const name = $("#mem-name").value.trim();
  const form = new FormData();
  form.append("file", file);
  if (name) form.append("contact_name", name);
  input.disabled = true;
  const isImage = file.type.startsWith("image/");
  status("#memory-status", isImage ? "Reading screenshot…" : "Reading the recording… this can take a few minutes.");
  try {
    const result = await api("/api/recording", { method: "POST", body: form });
    status("#memory-status", `${result.contact}: ${result.saved} messages saved.`);
    loadContacts();
  } catch (error) {
    status("#memory-status", error.message, true);
  }
  input.value = "";
  input.disabled = false;
});


function replyFromLink() {
  if (!location.hash.startsWith("#reply=")) return;
  let text = "";
  try { text = decodeURIComponent(location.hash.slice(7)); } catch { /* cut-off text */ }
  history.replaceState(null, "", location.pathname);
  if (!text.trim()) return;
  $("#message").value = text.slice(-5000);
  $("#suggest").click();
}
window.addEventListener("hashchange", replyFromLink);
replyFromLink();
