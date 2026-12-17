// Evidence page: lay out Astra's reads on the clip's timeline, make every second jump the player, follow a check.
(() => {
  const main = document.querySelector("main.evidence[data-task]");
  if (!main) return;
  const task = main.dataset.task;

  // The timeline: a playhead that follows the player, and a click anywhere jumps there.
  function wireTimeline() {
    const tl = main.querySelector(".timeline");
    const svg = tl?.querySelector("svg.tl");
    const head = svg?.querySelector(".playhead");
    const video = main.querySelector("video.clip");
    if (!tl || !svg || !head || !video) return;
    const d = parseFloat(tl.dataset.duration || "0");
    const place = () => {
      const x = `${Math.max(0, Math.min(1, video.currentTime / d)) * 100}%`;
      head.setAttribute("x1", x);
      head.setAttribute("x2", x);
    };
    video.addEventListener("timeupdate", place);
    video.addEventListener("play", () => svg.classList.add("playing"));
    video.addEventListener("seeked", () => { svg.classList.add("playing"); place(); });
    svg.addEventListener("click", (ev) => {
      const r = svg.getBoundingClientRect();
      const t = ((ev.clientX - r.left) / r.width) * d;
      video.currentTime = Math.max(0, Math.min(d, t));
      place();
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

  wireTimeline();
  if (main.dataset.status === "checking" || main.dataset.status === "awaiting_clip") follow();
  const t = parseFloat(new URLSearchParams(location.search).get("t") || "NaN");
  if (!Number.isNaN(t)) main.querySelector("video.clip")?.addEventListener("loadedmetadata", () => seek(t), { once: true });
})();
