// Capture page: send the filmed clip with progress, then follow the check until the verdict lands.
(() => {
  const main = document.querySelector("main.capture[data-task]");
  if (!main) return;
  document.documentElement.classList.add("js");
  const task = main.dataset.task;
  const k = main.dataset.k;
  const input = main.querySelector('input[type="file"]');
  const progress = main.querySelector(".progress");
  const bar = main.querySelector(".progress .bar");
  const state = main.querySelector(".progress .state");
  const result = main.querySelector(".result");
  const form = main.querySelector("form.send");

  const say = (text) => { state.textContent = text; };

  async function follow() {
    for (let i = 0; i < 240; i++) {
      const r = await fetch(`/t/${encodeURIComponent(task)}.json`, { cache: "no-store" });
      if (r.ok) {
        const v = await r.json();
        result.innerHTML = v.html; // server-built from the same view, escaped there
        if (v.status === "done" || v.status === "expired") {
          progress.hidden = true;
          const a = document.createElement("a");
          a.href = `/t/${encodeURIComponent(task)}`;
          a.className = "nojs evidence-link";
          a.textContent = "Open the evidence";
          result.appendChild(a);
          return;
        }
      }
      await new Promise((res) => setTimeout(res, 2000));
    }
  }

  if (main.dataset.status === "checking") { progress.hidden = false; say("Watching and listening"); follow(); }

  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    if (!file) return;
    form.hidden = true;
    progress.hidden = false;
    say("Sending");
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/c/${encodeURIComponent(task)}/clip?k=${encodeURIComponent(k)}`);
    xhr.setRequestHeader("content-type", file.type || "application/octet-stream");
    xhr.upload.onprogress = (ev) => { if (ev.lengthComputable) bar.style.setProperty("--p", String(ev.loaded / ev.total)); };
    xhr.onload = () => {
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON: shown below */ }
      if (xhr.status >= 200 && xhr.status < 300) {
        bar.style.setProperty("--p", "1");
        say("Watching and listening");
        follow();
      } else {
        say(body.text || "The clip could not be sent.");
        form.hidden = false;
      }
    };
    xhr.onerror = () => { say("The connection dropped. Try again."); form.hidden = false; };
    xhr.send(file);
  });
})();
