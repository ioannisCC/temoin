// Evidence page: lay out Astra's reads on the clip's timeline, make every second jump the player, follow a check.
(() => {
  const main = document.querySelector("main.evidence[data-task]");
  if (!main) return;
  const task = main.dataset.task;

  function layReads() {
    const reads = [...main.querySelectorAll(".lanes .read")];
    reads.forEach((el, i) => {
      el.style.setProperty("--a", el.dataset.a);
      el.style.setProperty("--b", el.dataset.b);
      el.style.setProperty("--row", String(i % 4));
      const fps = parseFloat(el.dataset.fps || "0");
      el.style.setProperty("--o", String(Math.min(1, 0.35 + fps / 12)));
    });
  }

  // Jump to a second: start a beat before it, so the moment is seen arriving, then pause just after.
  let stopAt = null;
  function seek(t) {
    const video = main.querySelector("video.clip");
    if (!video || Number.isNaN(t)) return;
    video.currentTime = Math.max(0, t - 1.2);
    stopAt = t + 0.9;
    video.play().catch(() => {});
  }
  main.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-seek]");
    if (b) seek(parseFloat(b.dataset.seek));
  });
  main.addEventListener("timeupdate", (ev) => {
    if (stopAt !== null && ev.target.currentTime >= stopAt) { ev.target.pause(); stopAt = null; }
  }, true);

  async function follow() {
    for (let i = 0; i < 240; i++) {
      await new Promise((res) => setTimeout(res, 2000));
      const r = await fetch(`/t/${encodeURIComponent(task)}.json`, { cache: "no-store" });
      if (!r.ok) continue;
      const v = await r.json();
      if (v.status === main.dataset.status && v.status !== "done") continue;
      if (v.status !== "done" && v.status !== "expired") { main.dataset.status = v.status; continue; }
      location.reload(); // the finished page is server-rendered in full
      return;
    }
  }

  layReads();
  if (main.dataset.status === "checking" || main.dataset.status === "awaiting_clip") follow();
  const t = parseFloat(new URLSearchParams(location.search).get("t") || "NaN");
  if (!Number.isNaN(t)) main.querySelector("video.clip")?.addEventListener("loadedmetadata", () => seek(t), { once: true });
})();
