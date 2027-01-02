const $ = (selector) => document.querySelector(selector);

document.querySelectorAll("nav [data-view]").forEach((tab) => tab.addEventListener("click", () => {
  document.querySelectorAll("nav [data-view]").forEach((other) => other.setAttribute("aria-selected", other === tab));
  $("#videos").hidden = tab.dataset.view !== "videos";
  $("#outfit").hidden = tab.dataset.view !== "outfit";
  $("#generator").hidden = tab.dataset.view !== "generator";
  $("#photos").hidden = tab.dataset.view !== "photos";
  $("#saved").hidden = tab.dataset.view !== "saved";
  if (tab.dataset.view === "saved") loadMedia();
  if (tab.dataset.view === "generator") {
    loadDescription();
    loadMe();
  }
}));

// ---- Video ----
let playing = "", made = "";
let controller = null;
const note = (text, isError = false) => {
  $("#video-status").textContent = text;
  $("#video-status").classList.toggle("error", isError);
};

$("#clips").addEventListener("change", () => {
  const files = [...$("#clips").files];
  if (!files.length) return;
  URL.revokeObjectURL(playing);
  playing = URL.createObjectURL(files[0]);
  $("#player").src = playing;
  $("#picked").textContent = files.map((file, i) => `${i + 1}. ${file.name}`).join("  ");
  $("#save").hidden = true;
  note("");
});

$("#stop").addEventListener("click", () => {
  if (controller) {
    controller.abort();
    controller = null;
  }
  $("#make").disabled = false;
  $("#stop").hidden = true;
  note("Stopped.");
});

$("#make").addEventListener("click", async () => {
  const files = [...$("#clips").files];
  if (!files.length) return note("Pick a video first.", true);
  if (files.length > 5) return note("Pick 5 videos or fewer.", true);
  if (files.reduce((sum, file) => sum + file.size, 0) > 100 * 1024 * 1024) {
    return note("Those videos are over 100 MB together.", true);
  }
  const form = new FormData();
  files.forEach((file) => form.append("files", file));
  for (const name of ["shape", "text", "position"]) form.append(name, $(`#${name}`).value);
  form.append("start", $("#start").value || 0);
  form.append("end", $("#end").value || 0);
  $("#make").disabled = true;
  $("#stop").hidden = false;
  note("Making your video… this can take a few minutes. Keep this page open.");
  controller = new AbortController();
  try {
    const response = await fetch("/api/video/edit", { method: "POST", body: form, signal: controller.signal });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : `Something went wrong (${response.status}).`);
    }
    const blob = await response.blob();
    URL.revokeObjectURL(made);
    made = URL.createObjectURL(blob);
    $("#player").src = made;
    $("#save").href = made;
    $("#save").hidden = false;
    note("Done. Press play, then Save video.");
  } catch (error) {
    if (error.name === "AbortError") {
      note("Stopped.");
    } else {
      note(error.message || String(error), true);
    }
  } finally {
    $("#make").disabled = false;
    $("#stop").hidden = true;
    controller = null;
  }
});

// ---- Outfit swap ----
let outfitController = null;
const outfitNote = (text, isError = false) => {
  $("#outfit-status").textContent = text;
  $("#outfit-status").classList.toggle("error", isError);
};

$("#outfit-cancel").addEventListener("click", async () => {
  if (outfitController) {
    outfitController.abort();
    outfitController = null;
  }
  try {
    await fetch("/api/video/outfit-cancel", { method: "POST" });
  } catch {}
  $("#swap").disabled = false;
  $("#outfit-cancel").hidden = true;
  outfitNote("Cancelled.");
});

$("#swap").addEventListener("click", async () => {
  const personFile = $("#person-photo").files[0];
  const outfitFile = $("#outfit-photo").files[0];
  if (!personFile || !outfitFile) return outfitNote("Pick both a person photo and an outfit photo.", true);
  const form = new FormData();
  form.append("person", personFile);
  form.append("outfit", outfitFile);
  $("#swap").disabled = true;
  $("#outfit-cancel").hidden = false;
  outfitNote("Swapping outfit… this can take a few minutes. Keep this page open.");
  $("#outfit-result").hidden = true;
  $("#outfit-save").hidden = true;
  outfitController = new AbortController();
  try {
    const response = await fetch("/api/video/outfit-swap", { method: "POST", body: form, signal: outfitController.signal });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : `Something went wrong (${response.status}).`);
    }
    $("#outfit-result").src = data.url;
    $("#outfit-result").hidden = false;
    $("#outfit-save").href = data.url;
    $("#outfit-save").download = data.name;
    $("#outfit-save").hidden = false;
    outfitNote("Done. The image is saved on the server.");
  } catch (error) {
    if (error.name === "AbortError") {
      outfitNote("Cancelled.");
    } else {
      outfitNote(error.message || String(error), true);
    }
  } finally {
    $("#swap").disabled = false;
    $("#outfit-cancel").hidden = true;
    outfitController = null;
  }
});

// ---- Generator + me library ----
async function loadDescription() {
  try {
    const data = await fetch("/api/generator/profile").then(r => r.json());
    $("#description").value = data.description || "";
  } catch {}
}

$("#save-desc").addEventListener("click", async () => {
  const desc = $("#description").value.trim();
  try {
    const response = await fetch("/api/generator/profile", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({description: desc})
    });
    if (!response.ok) throw new Error("Save failed");
    $("#desc-status").textContent = "Description saved.";
    $("#desc-status").classList.remove("error");
  } catch (e) {
    $("#desc-status").textContent = e.message || "Could not save.";
    $("#desc-status").classList.add("error");
  }
});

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

function addMessage(text, who) {
  const div = document.createElement("div");
  div.className = "msg " + who;
  div.textContent = text;
  $("#chat").appendChild(div);
  $("#chat").scrollTop = $("#chat").scrollHeight;
}

$("#send").addEventListener("click", async () => {
  const input = $("#chat-input").value.trim();
  if (!input) return;
  addMessage(input, "you");
  $("#chat-input").value = "";
  const desc = $("#description").value.trim();
  const full = desc ? `${desc}\n\n${input}` : input;
  addMessage("Full prompt for generation (library references will be used for consistency):\n" + full, "system");
});

$("#chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("#send").click();
});

// ---- Photo fix ----
const canvas = $("#photo"), context = canvas.getContext("2d", { willReadFrequently: true });
const sliders = ["#bright", "#contrast", "#color", "#warm"].map($);
let original = null;

function draw() {
  if (!original) return;
  const [bright, contrast, color, warm] = sliders.map((slider) => Number(slider.value));
  const out = new ImageData(new Uint8ClampedArray(original.data), original.width, original.height);
  const d = out.data, c = 1 + contrast / 100, s = 1 + color / 100;
  for (let i = 0; i < d.length; i += 4) {
    const r = (d[i] - 128) * c + 128 + bright + warm;
    const g = (d[i + 1] - 128) * c + 128 + bright;
    const b = (d[i + 2] - 128) * c + 128 + bright - warm;
    const grey = 0.299 * r + 0.587 * g + 0.114 * b;
    d[i] = grey + (r - grey) * s;
    d[i + 1] = grey + (g - grey) * s;
    d[i + 2] = grey + (b - grey) * s;
  }
  context.putImageData(out, 0, 0);
}

$("#pick-photo").addEventListener("change", async () => {
  const file = $("#pick-photo").files[0];
  if (!file) return;
  const picture = await createImageBitmap(file);
  const scale = Math.min(1, 2000 / Math.max(picture.width, picture.height));
  canvas.width = Math.round(picture.width * scale);
  canvas.height = Math.round(picture.height * scale);
  context.drawImage(picture, 0, 0, canvas.width, canvas.height);
  original = context.getImageData(0, 0, canvas.width, canvas.height);
  canvas.hidden = false;
  draw();
});

sliders.forEach((slider) => slider.addEventListener("change", draw));
$("#reset").addEventListener("click", () => { sliders.forEach((slider) => { slider.value = 0; }); draw(); });
$("#save-photo").addEventListener("click", () => {
  if (!original) return;
  canvas.toBlob((blob) => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "photo.jpg";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }, "image/jpeg", 0.92);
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
