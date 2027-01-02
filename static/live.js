// Share a tab once, then read it whenever the button is pressed. Nothing is read otherwise.
(() => {
  const box = $("#live-box"), live = $("#live"), share = $("#share-screen");
  const read = $("#live-read"), nameInput = $("#live-name"), note = $("#live-status"), list = $("#live-options");
  const float = $("#live-float");
  let stream = null, video = null, floating = null;

  const say = (text, isError = false) => {
    note.textContent = text;
    note.classList.toggle("error", isError);
  };

  function stop() {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = video = null;
    if (floating) floating.close();
    live.hidden = true;
    share.hidden = false;
    list.textContent = "";
    say("");
  }

  share.addEventListener("click", async () => {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      return status("#reply-status", "Screen sharing needs Chrome or Edge on a computer. Use the screenshot upload instead.", true);
    }
    const options = { video: { displaySurface: "browser" }, audio: false };
    if (window.CaptureController) {
      options.controller = new CaptureController();
    }
    try {
      stream = await navigator.mediaDevices.getDisplayMedia(options);
    } catch {
      return status("#reply-status", "Screen share was cancelled or blocked.", true);
    }
    try { options.controller?.setFocusBehavior("no-focus-change"); } catch { /* only for tabs and windows */ }
    video = document.createElement("video");
    video.muted = true;
    video.srcObject = stream;
    video.play().catch(() => {});
    stream.getVideoTracks()[0].addEventListener("ended", stop);
    live.hidden = false;
    share.hidden = true;
    float.hidden = !window.documentPictureInPicture;
    status("#reply-status", "");
    say("Sharing. Pop out the box, then go to your chat tab.");
  });

  async function frame() {
    let source = video;
    if (window.ImageCapture) {
      const timeout = new Promise((resolve) => setTimeout(resolve, 2000));
      const grabbed = await Promise.race([
        new ImageCapture(stream.getVideoTracks()[0]).grabFrame().catch(() => null), timeout,
      ]);
      if (grabbed) source = grabbed;
    }
    const canvas = document.createElement("canvas");
    canvas.width = source.videoWidth || source.width;
    canvas.height = source.videoHeight || source.height;
    if (!canvas.width) throw new Error("Nothing to read yet. Open the shared tab once, then try again.");
    canvas.getContext("2d").drawImage(source, 0, 0);
    return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  }

  function show(options) {
    list.textContent = "";
    (options || []).forEach((text) => {
      // Build inside whichever window the box is in.
      const doc = list.ownerDocument;
      const item = doc.createElement("div");
      item.className = "option";
      const line = doc.createElement("div");
      line.textContent = text;
      const button = doc.createElement("button");
      button.className = "button";
      button.textContent = "Copy";
      button.onclick = async () => {
        try {
          await doc.defaultView.navigator.clipboard.writeText(text);
          button.textContent = "Copied ✓";
        } catch {
          say("Couldn't copy. Select the text and copy it.", true);
        }
      };
      item.append(line, button);
      list.append(item);
    });
  }

  read.addEventListener("click", async () => {
    read.disabled = true;
    list.textContent = "";
    say("Reading the chat…");
    try {
      const form = new FormData();
      form.append("file", await frame(), "screen.jpg");
      form.append("style", "casual");
      form.append("contact_name", nameInput.value.trim());
      form.append("confirm_new", "true");
      const result = await api("/api/screen", { method: "POST", body: form });
      if (result.status !== "ok") {
        say("Type the person's name above, then press the button again.", true);
      } else {
        show(result.options);
        say(`Replies for ${result.contact}`);
      }
    } catch (error) {
      say(error.message || String(error), true);
    } finally {
      read.disabled = false;
    }
  });
  // A typed name belongs to one chat only: never carry it into another person's memory.
  list.addEventListener("click", () => { nameInput.value = ""; });

  float.addEventListener("click", async () => {
    try {
      floating = await documentPictureInPicture.requestWindow({ width: 360, height: 520 });
    } catch {
      return say("Couldn't open the floating box.", true);
    }
    document.querySelectorAll('link[rel="stylesheet"], style').forEach((s) => floating.document.head.append(s.cloneNode(true)));
    floating.document.body.style.padding = "10px";
    floating.document.body.append(box);
    float.hidden = true;
    floating.addEventListener("pagehide", () => {
      live.prepend(box);
      floating = null;
      float.hidden = false;
    });
  });

  $("#live-stop").addEventListener("click", stop);
})();

// Phone browsers can't share the screen, so don't show a button that can't work.
if (!navigator.mediaDevices?.getDisplayMedia) {
  $("#share-screen").hidden = true;
  $("#share-screen").nextElementSibling.textContent =
    "On your phone, use the floating 💬 button from the Reply Button app, or upload a screenshot below.";
}
