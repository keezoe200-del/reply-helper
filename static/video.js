const $ = (selector) => document.querySelector(selector);

document.querySelectorAll("nav [data-view]").forEach((tab) => tab.addEventListener("click", () => {
  document.querySelectorAll("nav [data-view]").forEach((other) => other.setAttribute("aria-selected", other === tab));
  $("#library").hidden = tab.dataset.view !== "library";
  $("#generator").hidden = tab.dataset.view !== "generator";
  $("#saved").hidden = tab.dataset.view !== "saved";
  if (tab.dataset.view === "saved") loadMedia();
  if (tab.dataset.view === "library") loadMe();
}));

// ---- Library ----
async function loadMe() {
  const list = $("#me-list");
  list.innerHTML = "<p class='hint'>Loading library…</p>";
  try {
    const data = await fetch("/api/me").then(r => r.json());
    list.innerHTML = "";
    if (!data.items || !data.items.length) {
      list.innerHTML = "<p class='hint'>No photos or videos yet. Add some so generations stay consistent.</p>";
      return;
    }
    data.items.forEach(item => {
      const div = document.createElement("div");
      div.className = "me-item";
      if (item.type === "video") {
        const v = document.createElement("video");
        v.src = item.url;
        v.controls = true;
        v.muted = true;
        div.appendChild(v);
      } else {
        const img = document.createElement("img");
        img.src = item.url;
        img.alt = item.name;
        div.appendChild(img);
      }
      const del = document.createElement("button");
      del.textContent = "×";
      del.title = "Remove from library";
      del.onclick = async () => {
        if (!confirm("Remove this from your library?")) return;
        await fetch("/api/me/" + item.name, { method: "DELETE" });
        loadMe();
      };
      div.appendChild(del);
      list.appendChild(div);
    });
  } catch {
    list.innerHTML = "<p class='status error'>Could not load library.</p>";
  }
}

$("#add-me").addEventListener("change", async () => {
  const files = [...$("#add-me").files];
  if (!files.length) return;
  for (const file of files) {
    const form = new FormData();
    form.append("file", file);
    try {
      await fetch("/api/me", { method: "POST", body: form });
    } catch {}
  }
  $("#add-me").value = "";
  loadMe();
});

// ---- Generator ----
let genRefs = [];
let genController = null;

function renderGenRefs() {
  const list = $("#gen-refs");
  list.innerHTML = "";
  genRefs.forEach((file, i) => {
    const div = document.createElement("div");
    div.className = "ref-item";
    const url = URL.createObjectURL(file);
    if (file.type.startsWith("video/")) {
      const v = document.createElement("video");
      v.src = url;
      v.muted = true;
      div.appendChild(v);
    } else {
      const img = document.createElement("img");
      img.src = url;
      div.appendChild(img);
    }
    const del = document.createElement("button");
    del.textContent = "×";
    del.onclick = () => {
      genRefs.splice(i, 1);
      renderGenRefs();
    };
    div.appendChild(del);
    list.appendChild(div);
  });
}

$("#gen-refs-input").addEventListener("change", () => {
  const files = [...$("#gen-refs-input").files];
  genRefs.push(...files);
  $("#gen-refs-input").value = "";
  renderGenRefs();
});

function addMessage(text, who) {
  const div = document.createElement("div");
  div.className = "msg " + who;
  div.textContent = text;
  $("#chat").appendChild(div);
  $("#chat").scrollTop = $("#chat").scrollHeight;
}

$("#gen-cancel").addEventListener("click", () => {
  if (genController) {
    genController.abort();
    genController = null;
  }
  $("#send").disabled = false;
  $("#gen-cancel").hidden = true;
  addMessage("Cancelled.", "system");
});

$("#send").addEventListener("click", async () => {
  const input = $("#chat-input").value.trim();
  if (!input) return;
  const mode = $("#gen-mode").value;
  const model = $("#gen-model").value;
  const extra = genRefs.length ? ` (+${genRefs.length} extra attachment${genRefs.length > 1 ? "s" : ""})` : "";
  addMessage(input + extra, "you");
  $("#chat-input").value = "";
  addMessage(`Generating with ${model} / ${mode}…`, "system");
  $("#send").disabled = true;
  $("#gen-cancel").hidden = false;
  const form = new FormData();
  form.append("prompt", input);
  form.append("mode", mode);
  form.append("model", model);
  genRefs.forEach(f => form.append("files", f));
  genController = new AbortController();
  try {
    const response = await fetch("/api/generate", { method: "POST", body: form, signal: genController.signal });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.detail || `Error ${response.status}`);
    }
    addMessage(`Done: ${data.url}`, "system");
    const img = document.createElement("img");
    img.src = data.url;
    img.style.maxWidth = "100%";
    img.style.borderRadius = "8px";
    $("#chat").appendChild(img);
    $("#chat").scrollTop = $("#chat").scrollHeight;
    genRefs = [];
    renderGenRefs();
  } catch (e) {
    if (e.name === "AbortError") {
      addMessage("Cancelled.", "system");
    } else {
      addMessage("Failed: " + (e.message || e), "system");
    }
  } finally {
    $("#send").disabled = false;
    $("#gen-cancel").hidden = true;
    genController = null;
  }
});

$("#chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("#send").click();
});

// ---- Saved media ----
async function loadMedia() {
  const list = $("#media-list");
  list.innerHTML = "<p class='hint'>Loading…</p>";
  try {
    const data = await fetch("/api/media").then(r => r.json());
    list.innerHTML = "";
    if (!data.items || !data.items.length) {
      list.innerHTML = "<p class='hint'>Nothing saved yet.</p>";
      return;
    }
    data.items.forEach(item => {
      const div = document.createElement("div");
      div.className = "media-item";
      const link = document.createElement("a");
      link.href = item.url;
      link.target = "_blank";
      link.textContent = item.name;
      const del = document.createElement("button");
      del.textContent = "Delete";
      del.onclick = async () => {
        if (!confirm("Delete this file?")) return;
        await fetch("/api/media/" + item.name, { method: "DELETE" });
        loadMedia();
      };
      div.append(link, del);
      list.append(div);
    });
  } catch {
    list.innerHTML = "<p class='status error'>Could not load saved media.</p>";
  }
}

loadMedia();
