// Témoin home page: the band's one load sequence, the scrubbable evidence timeline, the copy button.
// The page reads complete without this file: the band's resting state is its last frame.
(() => {
  "use strict";
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const ease = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);
  const span = (t, a, b) => ease((t - a) / (b - a));

  // -- the band: read 1 sweeps the whole clip, read 2 the two seconds round the drop, then the cut at 4.6 s --------
  const band = document.getElementById("band");
  if (band) {
    const status = band.querySelector(".band-status");
    const replay = band.querySelector(".replay");
    const final = status ? status.textContent : "";
    const set = (k, v) => band.style.setProperty(k, String(v));
    const CODE_AT = 13.75; // 1.1 s of 8, in %
    const frame = (t) => {
      const read1 = span(t, 300, 2100); // head 0 -> 100 %
      const read2 = span(t, 2500, 3400); // head 45 -> 70 %
      let head = 0;
      let headO = 0;
      if (t >= 300 && t < 2250) { head = read1 * 100; headO = t < 2100 ? 1 : 1 - span(t, 2100, 2250); }
      else if (t >= 2400 && t < 3550) { head = 45 + read2 * 25; headO = t < 3400 ? span(t, 2400, 2500) : 1 - span(t, 3400, 3550); }
      set("--p", read1);
      set("--head", head.toFixed(2));
      set("--head-o", headO.toFixed(3));
      set("--r2", t < 3600 ? span(t, 2200, 2450) : 1 - span(t, 4300, 4700));
      set("--code", read1 * 100 >= CODE_AT ? span(t, 300 + (CODE_AT / 100) * 1800, 300 + (CODE_AT / 100) * 1800 + 250) : 0);
      set("--cut", span(t, 3600, 3950));
      set("--line", span(t, 3800, 4250));
      set("--dot", span(t, 4150, 4400));
      set("--v", span(t, 4400, 4900));
      if (status) {
        status.textContent = t < 2250 ? "First read: the whole clip, with sound"
          : t < 3600 ? "Second read: 3.6 to 5.6 s, up close"
          : t < 4400 ? "Running 7 checks" : final;
      }
    };
    const run = () => {
      if (reduce) return;
      if (replay) replay.hidden = true;
      const t0 = performance.now();
      const tick = (now) => {
        const t = now - t0;
        frame(t);
        if (t < 5000) requestAnimationFrame(tick);
        else if (replay) replay.hidden = false;
      };
      frame(0);
      requestAnimationFrame(tick);
    };
    if (replay) replay.addEventListener("click", run);
    run();
  }

  // -- the evidence panel: an example clip's motion and sound, a playhead you can drag, jump or play ---------------
  const panel = document.querySelector("[data-evidence]");
  if (panel) {
    const plot = panel.querySelector(".ev-plot");
    const svg = panel.querySelector(".ev-svg");
    const clock = panel.querySelector(".ev-clock");
    const now = panel.querySelector(".ev-now");
    const playBtn = panel.querySelector("[data-play]");
    const D = 8;
    const W = 800;
    const H = 240;
    const MID = H / 2;
    const bump = (t, c, w) => Math.exp(-((t - c) * (t - c)) / (2 * w * w));
    const motion = (t) => clamp(0.05 + 0.03 * Math.abs(Math.sin(t * 9.1) * Math.sin(t * 2.3))
      + (t > 1.6 && t < 4.3 ? 0.18 + 0.12 * Math.sin((t - 1.6) * 2.2) : 0) + 0.85 * bump(t, 4.45, 0.22), 0, 1);
    const sound = (t) => clamp(0.04 + 0.05 * Math.abs(Math.sin(t * 23.7) * Math.cos(t * 5.1))
      + (t > 0.9 && t < 1.55 ? 0.38 + 0.12 * Math.abs(Math.sin(t * 31)) : 0) + 0.95 * bump(t, 4.62, 0.06), 0, 1);
    const ns = "http://www.w3.org/2000/svg";
    const el = (tag, attrs) => { const n = document.createElementNS(ns, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); return n; };
    if (svg) {
      let d = `M0 ${MID - 2}`;
      for (let i = 0; i <= 200; i++) { const t = (i / 200) * D; d += ` L${((t / D) * W).toFixed(1)} ${(MID - 2 - motion(t) * (MID - 10)).toFixed(1)}`; }
      d += ` L${W} ${MID - 2} Z`;
      svg.appendChild(el("path", { d, fill: "#F5F4F2" }));
      for (let i = 0; i < 100; i++) {
        const t = (i + 0.5) * (D / 100);
        const h = Math.max(2, sound(t) * (MID - 10));
        svg.appendChild(el("rect", { x: ((i * W) / 100 + 1.5).toFixed(1), y: MID + 2, width: (W / 100 - 3).toFixed(1), height: h.toFixed(1), fill: "#F5F4F2" }));
      }
    }
    const EVENTS = [
      [0, "The bin, and a hand holding the parcel above it."],
      [0.9, "“Amber four” is said behind the camera. Astra writes down what it hears; Témoin compares."],
      [1.6, "The hand carries the parcel over the open bin."],
      [4.2, "The parcel drops. It lands at 4.6 s, and the thud is heard in the same second."],
      [5.0, "The parcel is in the bin. Nothing else moves until the end of the clip."],
    ];
    let t = 0;
    let playing = 0;
    const show = (v) => {
      t = clamp(v, 0, D);
      panel.style.setProperty("--t", t.toFixed(3));
      if (clock) clock.textContent = `${t.toFixed(1)} s`;
      if (plot) { plot.setAttribute("aria-valuenow", t.toFixed(1)); plot.setAttribute("aria-valuetext", `${t.toFixed(1)} seconds`); }
      let text = EVENTS[0][1];
      for (const [at, s] of EVENTS) if (t >= at) text = s;
      if (now && now.textContent !== text) now.textContent = text;
    };
    let auto = !reduce; // plays itself while on screen, until the reader takes over
    let visible = false;
    let again = 0;
    const stop = () => { if (playing) cancelAnimationFrame(playing); playing = 0; if (playBtn) { playBtn.textContent = "Play"; playBtn.setAttribute("aria-pressed", "false"); } };
    const takeOver = () => { auto = false; clearTimeout(again); };
    const autoplay = () => { if (auto && visible && !playing) { show(0); play(); } };
    const play = () => {
      if (playing) return stop();
      if (t >= D - 0.05) show(0);
      let last = performance.now();
      if (playBtn) { playBtn.textContent = "Pause"; playBtn.setAttribute("aria-pressed", "true"); }
      const step = (n) => {
        show(t + (n - last) / 1000); last = n;
        if (t < D) playing = requestAnimationFrame(step);
        else { stop(); if (auto) again = setTimeout(autoplay, 1600); }
      };
      playing = requestAnimationFrame(step);
    };
    const fromPointer = (ev) => { const r = plot.getBoundingClientRect(); show(((ev.clientX - r.left) / r.width) * D); };
    if (plot) {
      plot.addEventListener("pointerdown", (ev) => { takeOver(); stop(); plot.setPointerCapture(ev.pointerId); fromPointer(ev); });
      plot.addEventListener("pointermove", (ev) => { if (plot.hasPointerCapture(ev.pointerId)) fromPointer(ev); });
      plot.addEventListener("keydown", (ev) => {
        const k = { ArrowRight: 0.1, ArrowLeft: -0.1, PageUp: 1, PageDown: -1 }[ev.key];
        if (k !== undefined) { ev.preventDefault(); takeOver(); stop(); show(t + k); }
        else if (ev.key === "Home") { ev.preventDefault(); show(0); }
        else if (ev.key === "End") { ev.preventDefault(); show(D); }
      });
    }
    panel.querySelectorAll("[data-t]").forEach((b) => b.addEventListener("click", () => {
      takeOver();
      stop();
      const target = Number(b.getAttribute("data-t"));
      if (reduce) return show(target);
      const from = t;
      const t0 = performance.now();
      const glide = (n) => { const k = ease((n - t0) / 450); show(from + (target - from) * k); if (k < 1) requestAnimationFrame(glide); };
      requestAnimationFrame(glide);
    }));
    if (playBtn) playBtn.addEventListener("click", () => { takeOver(); play(); });
    show(0);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((seen) => {
        visible = seen.some((s) => s.isIntersecting);
        if (visible) autoplay();
        else if (auto && playing) stop();
      }, { threshold: 0.5 }).observe(panel);
    }
  }

  // -- copy the endpoint -------------------------------------------------------------------------------------------
  document.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", () => {
    const src = document.getElementById(b.getAttribute("data-copy"));
    if (!src) return;
    const text = src.textContent.trim();
    const done = (word) => { const was = b.textContent; b.textContent = word; setTimeout(() => { b.textContent = was; }, 1600); };
    const select = () => { const r = document.createRange(); r.selectNodeContents(src); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); done("Selected"); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(() => done("Copied"), select);
    else select();
  }));
})();

// WebMCP: the three tools for a browser agent on this page (navigator.modelContext, Chrome's early preview). Nothing
// happens in a browser without it. Each call goes to this site's own MCP endpoint, the same path every client uses.
(() => {
  "use strict";
  const mc = typeof navigator !== "undefined" ? navigator.modelContext : undefined;
  if (!mc || (typeof mc.registerTool !== "function" && typeof mc.provideContext !== "function")) return;
  let n = 0;
  const call = (name) => async (args) => {
    try {
      const r = await fetch("/mcp", {
        method: "POST",
        credentials: "omit",
        headers: { "content-type": "application/json", accept: "application/json, text/event-stream", "mcp-protocol-version": "2025-06-18" },
        body: JSON.stringify({ jsonrpc: "2.0", id: ++n, method: "tools/call", params: { name, arguments: args || {} } }),
        signal: AbortSignal.timeout ? AbortSignal.timeout(30000) : undefined,
      });
      const body = await r.json();
      const result = body && body.result;
      if (!result) return { content: [{ type: "text", text: "Témoin could not answer that call." }], isError: true };
      return { content: result.content || [], isError: !!result.isError };
    } catch (e) {
      return { content: [{ type: "text", text: "Témoin could not be reached. Try again in a minute." }], isError: true };
    }
  };
  const tools = [
    {
      name: "temoin_create_task",
      description: "Start a check of a physical task a person will do, before an agent pays them. Returns a one-time spoken code and a capture link for the worker.",
      inputSchema: { type: "object", properties: { description: { type: "string", minLength: 3, maxLength: 200 }, window_minutes: { type: "integer", minimum: 5, maximum: 1440 }, worker: { type: "string", minLength: 12, maxLength: 64, description: "Your own private id for the worker; Témoin keeps a track record under it." } }, required: ["description"] },
      annotations: { readOnlyHint: false },
      execute: call("create_task"),
    },
    {
      name: "temoin_get_verdict",
      description: "Read a task's verdict: confirmed or unverified, the evidence second and the reason. Pass wait true while it is checking.",
      inputSchema: { type: "object", properties: { task_id: { type: "string" }, wait: { type: "boolean" } }, required: ["task_id"] },
      annotations: { readOnlyHint: true },
      execute: call("get_verdict"),
    },
    {
      name: "temoin_get_track_record",
      description: "Read the track record Témoin keeps for a worker id passed to create_task: confirmed, unverified with reasons, expired without a clip, and the latest tasks.",
      inputSchema: { type: "object", properties: { worker: { type: "string", minLength: 12, maxLength: 64 } }, required: ["worker"] },
      annotations: { readOnlyHint: true },
      execute: call("get_track_record"),
    },
  ];
  if (typeof mc.registerTool === "function") tools.forEach((t) => { try { mc.registerTool(t); } catch (e) { /* already registered */ } });
  else mc.provideContext({ tools });
})();

// The vision roadmap draws its line once, when it scrolls into view. Without this script it shows drawn.
(() => {
  "use strict";
  const road = document.querySelector("[data-road]");
  if (!road || !("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  road.setAttribute("data-armed", "");
  const io = new IntersectionObserver((seen) => {
    if (seen.some((s) => s.isIntersecting)) { road.classList.add("in"); io.disconnect(); }
  }, { threshold: 0.4 });
  io.observe(road);
})();

// The nav bar hides while you scroll down and returns when you scroll up, or when a key moves focus into it.
(() => {
  "use strict";
  const bar = document.querySelector("[data-nav]");
  if (!bar) return;
  let last = window.scrollY;
  let queued = false;
  const update = () => {
    queued = false;
    const y = window.scrollY;
    if (y < 80 || y < last - 4) bar.classList.remove("is-hidden");
    else if (y > last + 4 && !bar.contains(document.activeElement)) bar.classList.add("is-hidden");
    last = y;
  };
  window.addEventListener("scroll", () => { if (!queued) { queued = true; requestAnimationFrame(update); } }, { passive: true });
  bar.addEventListener("focusin", () => bar.classList.remove("is-hidden"));
})();

// The statement's last line is marked in blue once, as it comes into view. Without this script it shows marked.
(() => {
  "use strict";
  const st = document.querySelector("[data-statement]");
  if (!st || !("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  st.setAttribute("data-armed", "");
  const io = new IntersectionObserver((seen) => {
    if (seen.some((s) => s.isIntersecting)) { setTimeout(() => st.classList.add("in"), 250); io.disconnect(); }
  }, { threshold: 0.6 });
  io.observe(st);
})();
