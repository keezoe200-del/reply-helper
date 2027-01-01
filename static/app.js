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

$$('[role="tab"]').forEach((tab) => tab.addEventListener("click", () => {
  $$('[role="tab"]').forEach((t) => t.setAttribute("aria-selected", t === tab));
  $$('[role="tabpanel"]').forEach((p) => (p.hidden = p.id !== tab.dataset.tab));
}));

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
        btn.textContent = "Copied ✓";
        setTimeout(() => (btn.textContent = "Copy"), 1500);
      } catch {
        status("#reply-status", "Couldn't copy. Select the text and copy it manually.", true);
      }
    };
    div.append(btn);
    box.append(div);
  });
  status("#reply-status", contact ? `Replies for ${contact}` : "");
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

// Share screen → capture a frame → read and reply
$("#share-screen").addEventListener("click", () => {
  busy($("#share-screen"), "#reply-status", "Opening screen share…", async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
      throw new Error("Screen sharing isn't supported in this browser. Open the site in Chrome, or use the screenshot upload instead.");
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({ video: { displaySurface: "browser" }, audio: false });
    } catch (err) {
      if (err.name === "NotAllowedError" || err.name === "AbortError") {
        throw new Error("Screen share was cancelled or blocked. Try again, or upload a screenshot instead.");
      }
      throw new Error("Couldn't start screen share: " + (err.message || err.name) + ". Try uploading a screenshot instead.");
    }
    status("#reply-status", "Capturing screen…");
    const video = document.createElement("video");
    video.srcObject = stream;
    video.muted = true;
    await video.play();
    await new Promise((r) => setTimeout(r, 800));
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 1080;
    canvas.height = video.videoHeight || 1920;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    stream.getTracks().forEach((t) => t.stop());
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    if (!blob || blob.size < 1000) throw new Error("Screen capture was blank. Try again or upload a screenshot.");
    const file = new File([blob], "screen.jpg", { type: "image/jpeg" });
    status("#reply-status", "Reading conversation…");
    await sendScreenImage(file);
  });
});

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

// Image generation
$("#generate").addEventListener("click", () => {
  const prompt = $("#prompt").value.trim();
  if (!prompt) return status("#image-status", "Describe the image first.", true);
  busy($("#generate"), "#image-status", "Generating… this can take a minute.", async () => {
    const { image } = await postJson("/api/image", { prompt });
    const picture = $("#picture");
    picture.src = image;
    picture.alt = prompt;
    picture.hidden = false;
    $("#image-hint").hidden = false;
    status("#image-status", "");
  });
});

// GIFs
let latestSearch = 0;
$("#gif-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = $("#gif-query").value.trim();
  if (!query) return;
  const search = ++latestSearch;
  $("#gif-query").blur();
  $("#grid").replaceChildren();
  status("#gif-status", "Searching…");
  try {
    const { giphyKey, giphyRating } = await api("/api/config");
    if (!giphyKey) throw new Error("GIFs aren't set up yet. Add GIPHY_API_KEY to .env.");
    const params = new URLSearchParams({ api_key: giphyKey, q: query, limit: 24, rating: giphyRating });
    const response = await fetch(`https://api.giphy.com/v1/gifs/search?${params}`);
    if (response.status === 429) throw new Error("Giphy's hourly limit was reached. Try again later.");
    if (!response.ok) throw new Error(`Giphy returned an error (${response.status}).`);
    const { data } = await response.json();
    if (search !== latestSearch) return;
    data.forEach(addGif);
    status("#gif-status", data.length ? "Tap a GIF to copy its link." : "No GIFs found.");
  } catch (error) {
    if (search === latestSearch) status("#gif-status", error.message, true);
  }
});

function addGif(gif) {
  const preview = gif.images.fixed_width;
  const button = document.createElement("button");
  const img = document.createElement("img");
  img.src = preview.url;
  img.width = preview.width;
  img.height = preview.height;
  img.alt = gif.title || "GIF";
  img.loading = "lazy";
  button.append(img);
  button.addEventListener("click", async () => {
    const url = gif.images.original.url;
    try {
      await copy(url);
      status("#gif-status", "Link copied ✓");
    } catch {
      window.prompt("Copy this link:", url);
    }
  });
  $("#grid").append(button);
}

// Memory tab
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
        historyDiv.innerHTML = "<div style='color:#888;'>Loading…</div>";
        try {
          const data = await api(`/api/contacts/${contact.id}/history`);
          historyDiv.innerHTML = "";
          if (!data.messages || !data.messages.length) {
            historyDiv.innerHTML = "<div style='color:#888;'>Nothing saved yet.</div>";
            return;
          }
          data.messages.forEach((m) => {
            const msg = document.createElement("div");
            msg.className = "msg";
            msg.innerHTML = `<div class="from">${m.from}</div><div>${m.text}</div>`;
            historyDiv.append(msg);
          });
        } catch (err) {
          historyDiv.innerHTML = `<div style='color:#f66;'>${err.message}</div>`;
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
  } catch (error) {
    status("#memory-status", error.message, true);
  }
}
$('[data-tab="memory"]').addEventListener("click", loadContacts);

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

// Computer "Reply" bookmark: sends the highlighted text here after the # (which never reaches server logs).
const bookmark = document.getElementById("bookmarklet");
bookmark.href = "javascript:" + encodeURIComponent(
  "(()=>{const t=String(getSelection()).trim();if(!t){alert('Highlight the messages first, then click Reply.');return}" +
  `window.open('${location.origin}/#reply='+encodeURIComponent(t.slice(-2000)),'replyhelper','width=440,height=720')})()`
);
bookmark.addEventListener("click", (event) => {
  event.preventDefault();
  alert("Drag this button up to your bookmarks bar. Then highlight messages on any page and click it.");
});

function replyFromLink() {
  if (!location.hash.startsWith("#reply=")) return;
  let text = "";
  try { text = decodeURIComponent(location.hash.slice(7)); } catch { /* cut-off text */ }
  history.replaceState(null, "", location.pathname);
  if (!text.trim()) return;
  document.querySelector('[data-tab="reply"]').click();
  $("#message").value = text.slice(-5000);
  $("#suggest").click();
}
window.addEventListener("hashchange", replyFromLink);
replyFromLink();
