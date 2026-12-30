/* Larry's Songs — frontend logic (vanilla JS, no dependencies) */
(() => {
  "use strict";

  // ------------------------------------------------------------------ //
  // Helpers
  // ------------------------------------------------------------------ //

  const $ = (sel, root = document) => root.querySelector(sel);

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key === "html") node.innerHTML = value; // trusted static SVG icons only
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key.startsWith("on") && typeof value === "function") {
        node.addEventListener(key.slice(2).toLowerCase(), value);
      } else if (key === "disabled") node.disabled = Boolean(value);
      else node.setAttribute(key, value === true ? "" : String(value));
    }
    const list = Array.isArray(children) ? children : [children];
    for (const child of list) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function formatTime(seconds) {
    if (!isFinite(seconds) || seconds < 0) return "0:00";
    const total = Math.floor(seconds);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return h > 0
      ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
      : `${m}:${String(s).padStart(2, "0")}`;
  }

  function formatLongDuration(ms) {
    const totalMinutes = Math.round((ms || 0) / 60000);
    if (totalMinutes < 1) return `${Math.round((ms || 0) / 1000)} sec`;
    if (totalMinutes < 60) return `${totalMinutes} min`;
    const h = Math.floor(totalMinutes / 60);
    const m = totalMinutes % 60;
    return m ? `${h} hr ${m} min` : `${h} hr`;
  }

  function safeName(value) {
    return (
      String(value || "")
        .replace(/[\\/:*?"<>|]+/g, " ")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 100) || "spotify"
    );
  }

  // ------------------------------------------------------------------ //
  // Icons + placeholder art
  // ------------------------------------------------------------------ //

  const svgPlay =
    '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
  const svgPause =
    '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>';
  const svgDownload =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>';
  const svgImage =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>';
  const svgSearch =
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>';
  const svgCheckCircle =
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><path d="m8 12.2 2.7 2.7L16 9.5"/></svg>';
  const svgAlert =
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.6 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.6a2 2 0 0 0-3.4 0Z"/><line x1="12" y1="9" x2="12" y2="13"/><circle cx="12" cy="17" r="0.5" fill="currentColor"/></svg>';
  const svgInfo =
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><line x1="12" y1="11" x2="12" y2="16.5"/><circle cx="12" cy="7.6" r="0.5" fill="currentColor"/></svg>';
  const svgChevronLeft =
    '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>';
  const svgChevronRight =
    '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>';
  const svgSpinner =
    '<svg class="spin-svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9"/></svg>';

  const PLACEHOLDER_COVER =
    "data:image/svg+xml;charset=utf-8," +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300" viewBox="0 0 300 300">' +
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">' +
        '<stop offset="0" stop-color="#ff8aa0"/><stop offset="1" stop-color="#d81e4b"/>' +
        "</linearGradient></defs>" +
        '<rect width="300" height="300" fill="url(#g)"/>' +
        '<path d="M122 205V98l78-17v96" fill="none" stroke="#ffffff" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>' +
        '<circle cx="106" cy="207" r="20" fill="#ffffff"/><circle cx="184" cy="180" r="20" fill="#ffffff"/>' +
        "</svg>"
    );

  function handleImgError(ev) {
    const img = ev.currentTarget;
    if (img.dataset.fallback === "1") return;
    img.dataset.fallback = "1";
    img.src = PLACEHOLDER_COVER;
  }

  // ------------------------------------------------------------------ //
  // DOM references
  // ------------------------------------------------------------------ //

  const form = $("#search-form");
  const input = $("#url-input");
  const pasteBtn = $("#paste-btn");
  const clearBtn = $("#clear-btn");
  const submitBtn = $("#submit-btn");
  const submitText = $("#submit-text");
  const searchSpinner = $("#search-spinner");
  const searchCard = $(".search-card");
  const resultSection = $("#result-section");
  const resultSkeleton = $("#result-skeleton");

  const themeToggle = $("#theme-toggle");
  const themeMeta = $("#theme-color-meta");
  const themeMedia =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-color-scheme: dark)")
      : null;
  const THEME_KEY = "larryssongs-theme";

  const toastEl = $("#toast");
  const toastIcon = $("#toast-icon");
  const toastMessage = $("#toast-message");
  const toastBar = $("#toast-bar");

  const playerEl = $("#global-player");
  const audio = $("#audio-element");
  const playerThumb = $("#player-thumb");
  const playerTitle = $("#player-title");
  const playerArtist = $("#player-artist");
  const playerToggleBtn = $("#player-toggle-btn");
  const playerCloseBtn = $("#player-close-btn");
  const playerCurrentTime = $("#player-current-time");
  const playerTotalTime = $("#player-total-time");
  const playerProgressBar = $("#player-progress-bar");
  const playerProgressFill = $("#player-progress-fill");

  // ------------------------------------------------------------------ //
  // State
  // ------------------------------------------------------------------ //

  const state = {
    entity: null,
    rows: [],
    rowByKey: new Map(),
    filterEls: null,
    actionEls: null,
    zip: { busy: false },
    single: { busy: false },
    preview: { key: null, btn: null, track: null, row: null, labelEl: null },
    toastTimer: null,
    resolveSeq: 0,
    pageBusy: false,
  };

  // ------------------------------------------------------------------ //
  // Light / dark theme
  // ------------------------------------------------------------------ //

  function savedTheme() {
    try {
      const value = localStorage.getItem(THEME_KEY);
      return value === "dark" || value === "light" ? value : null;
    } catch {
      return null;
    }
  }

  function effectiveTheme() {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr === "dark" || attr === "light") return attr;
    return themeMedia && themeMedia.matches ? "dark" : "light";
  }

  function syncThemeUi(theme) {
    if (!themeToggle) return;
    const dark = theme === "dark";
    const label = dark ? "Switch to light mode" : "Switch to dark mode";
    themeToggle.setAttribute("aria-pressed", String(dark));
    themeToggle.setAttribute("aria-label", label);
    themeToggle.setAttribute("title", label);
    if (themeMeta) themeMeta.setAttribute("content", dark ? "#120b10" : "#fff7f9");
  }

  function applyTheme(theme, persist = false) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, next);
      } catch {
        /* private mode / storage disabled — theme still applies for this page */
      }
    }
    syncThemeUi(next);
  }

  function initTheme() {
    if (!themeToggle) return;
    syncThemeUi(effectiveTheme());
    themeToggle.addEventListener("click", () => {
      applyTheme(effectiveTheme() === "dark" ? "light" : "dark", true);
    });
    if (themeMedia) {
      const onSystemChange = (event) => {
        if (!savedTheme()) applyTheme(event.matches ? "dark" : "light");
      };
      if (themeMedia.addEventListener) themeMedia.addEventListener("change", onSystemChange);
      else if (themeMedia.addListener) themeMedia.addListener(onSystemChange);
    }
    window.addEventListener("storage", (event) => {
      if (event.key !== THEME_KEY) return;
      const saved = savedTheme();
      applyTheme(saved || (themeMedia && themeMedia.matches ? "dark" : "light"));
    });
  }

  // ------------------------------------------------------------------ //
  // Toast
  // ------------------------------------------------------------------ //

  function toast(message, type = "info") {
    const icons = { success: svgCheckCircle, error: svgAlert, info: svgInfo };
    const duration = type === "error" ? 6500 : 4000;
    toastIcon.innerHTML = icons[type] || icons.info;
    toastMessage.textContent = message;
    toastEl.className = `toast ${type}`;
    toastEl.style.setProperty("--toast-duration", `${duration}ms`);
    toastBar.style.animation = "none";
    void toastBar.offsetWidth;
    toastBar.style.animation = "";
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => toastEl.classList.add("hidden"), duration);
  }

  // ------------------------------------------------------------------ //
  // API helpers
  // ------------------------------------------------------------------ //

  async function api(path, body) {
    let resp;
    try {
      resp = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (err) {
      throw new Error("Cannot reach the local server. Is it still running?");
    }
    let data = null;
    try {
      data = await resp.json();
    } catch (err) {
      /* ignore */
    }
    if (!resp.ok) throw new Error((data && data.error) || `Request failed (${resp.status}).`);
    return data;
  }

  async function pollJob(jobId, onUpdate) {
    for (;;) {
      let resp;
      try {
        resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
      } catch (err) {
        throw new Error("Lost connection to the local server.");
      }
      let job = null;
      try {
        job = await resp.json();
      } catch (err) {
        /* ignore */
      }
      if (!resp.ok) throw new Error((job && job.error) || "Could not read the job status.");
      if (onUpdate) {
        try {
          onUpdate(job);
        } catch (err) {
          console.error(err);
        }
      }
      if (job.status === "done" || job.status === "error") return job;
      await sleep(600);
    }
  }

  function triggerDownload(url) {
    const a = document.createElement("a");
    a.href = url;
    a.download = "";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 1500);
  }

  // ------------------------------------------------------------------ //
  // Input / resolve
  // ------------------------------------------------------------------ //

  function syncClearButton() {
    clearBtn.classList.toggle("hidden", !input.value);
  }

  function setResolving(loading) {
    submitBtn.disabled = loading;
    submitBtn.classList.toggle("is-busy", loading);
    searchCard.classList.toggle("is-loading", loading);
    searchSpinner.classList.toggle("hidden", !loading);
    submitText.textContent = loading ? "Fetching…" : "Download";
  }

  function showSkeleton(show, revealOld = true) {
    resultSkeleton.classList.toggle("hidden", !show);
    if (show) {
      resultSection.classList.add("hidden");
    } else if (revealOld && state.entity) {
      resultSection.classList.remove("hidden");
    }
  }

  async function resolveLink(rawUrl) {
    const url = String(rawUrl || "").trim();
    if (!url) {
      toast("Paste a Spotify link first.", "info");
      input.focus();
      return;
    }
    state.pageBusy = false;
    const seq = ++state.resolveSeq;
    setResolving(true);
    const skTimer = setTimeout(() => {
      if (seq === state.resolveSeq) showSkeleton(true);
    }, 90);
    try {
      const data = await api("/api/resolve", { url });
      if (seq !== state.resolveSeq) return;
      clearTimeout(skTimer);
      showSkeleton(false, false);
      renderResult(data);
      toast(`Found ${data.type}: ${data.name}`, "success");
      resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      if (seq === state.resolveSeq) {
        clearTimeout(skTimer);
        showSkeleton(false);
        toast((err && err.message) || "Could not resolve that link.", "error");
      }
    } finally {
      if (seq === state.resolveSeq) setResolving(false);
    }
  }

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    resolveLink(input.value);
  });

  input.addEventListener("input", syncClearButton);

  clearBtn.addEventListener("click", () => {
    input.value = "";
    syncClearButton();
    input.focus();
  });

  pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text && text.trim()) {
        input.value = text.trim();
        syncClearButton();
        input.focus();
      } else {
        toast("Your clipboard is empty.", "info");
      }
    } catch (err) {
      input.focus();
      toast("Clipboard access was blocked — press Ctrl+V in the box instead.", "info");
    }
  });

  function loadSample(url) {
    input.value = url;
    syncClearButton();
    resolveLink(url);
  }

  document.querySelectorAll(".sample-chip").forEach((chip) => {
    chip.addEventListener("click", () => loadSample(chip.dataset.url));
  });

  document.querySelectorAll("[data-sample]").forEach((link) => {
    link.addEventListener("click", (ev) => {
      ev.preventDefault();
      window.scrollTo({ top: 0, behavior: "smooth" });
      loadSample(link.dataset.sample);
    });
  });

  // ------------------------------------------------------------------ //
  // Preview player
  // ------------------------------------------------------------------ //

  function setPlayerButton(playing) {
    playerToggleBtn.innerHTML = playing ? svgPause : svgPlay;
    playerToggleBtn.title = playing ? "Pause" : "Play";
    playerEl.classList.toggle("is-playing", playing);
  }

  function setPreviewBtnIcon(playing) {
    const cur = state.preview;
    if (!cur.btn) return;
    cur.btn.classList.toggle("playing", playing);
    if (cur.row) cur.row.classList.toggle("paused", !playing);
    if (cur.btn.classList.contains("icon-btn")) {
      cur.btn.innerHTML = playing ? svgPause : svgPlay;
      cur.btn.title = playing ? "Pause preview" : "Play 30s preview";
    } else if (cur.labelEl) {
      cur.labelEl.textContent = playing ? "Pause preview" : "Preview 30s";
    }
  }

  function resetPreviewUI() {
    const cur = state.preview;
    if (cur.btn) {
      cur.btn.classList.remove("playing");
      if (cur.btn.classList.contains("icon-btn")) {
        cur.btn.innerHTML = svgPlay;
        cur.btn.title = "Play 30s preview";
      } else if (cur.labelEl) {
        cur.labelEl.textContent = "Preview 30s";
      }
    }
    if (cur.row) cur.row.classList.remove("playing", "paused");
  }

  function stopPreview(resetAll) {
    try {
      audio.pause();
    } catch (err) {
      /* ignore */
    }
    resetPreviewUI();
    if (resetAll) {
      audio.removeAttribute("src");
      try {
        audio.load();
      } catch (err) {
        /* ignore */
      }
      playerEl.classList.add("hidden");
      state.preview = { key: null, btn: null, track: null, row: null, labelEl: null };
      setPlayerButton(false);
      playerProgressFill.style.width = "0%";
      playerCurrentTime.textContent = "0:00";
      playerTotalTime.textContent = "0:30";
    }
  }

  function onPreviewError() {
    if (!audio.getAttribute("src")) return;
    toast("Preview unavailable for that track.", "error");
    stopPreview(true);
  }

  async function requestPreview(track, btn, rowKey) {
    if (track._previewLoading) return;
    track._previewLoading = true;
    btn.disabled = true;
    btn.innerHTML = svgSpinner;
    try {
      const data = await api("/api/preview", { id: track.id });
      const preview = (data && data.preview) || "";
      track.previewKnown = true;
      track._previewLoading = false;
      btn.innerHTML = svgPlay;
      if (!preview) {
        btn.disabled = true;
        btn.title = "No preview available";
        toast("No preview is available for that track.", "info");
        return;
      }
      track.preview = preview;
      btn.disabled = false;
      btn.title = "Play 30s preview";
      togglePreview(track, btn, rowKey);
    } catch (err) {
      track._previewLoading = false;
      btn.disabled = false;
      btn.innerHTML = svgPlay;
      toast((err && err.message) || "Could not load that preview.", "error");
    }
  }

  function togglePreview(track, btn, rowKey, labelEl = null) {
    if (!track.preview) return;
    const cur = state.preview;
    const same =
      cur.track && cur.track.id === track.id && cur.key === rowKey && cur.track.title === track.title;
    if (same) {
      if (audio.paused) {
        audio.play().catch(onPreviewError);
      } else {
        audio.pause();
      }
      return;
    }

    try {
      audio.pause();
    } catch (err) {
      /* ignore */
    }
    resetPreviewUI();

    const rec = state.rowByKey.get(rowKey);
    state.preview = {
      key: rowKey,
      btn,
      track,
      row: rec ? rec.row : null,
      labelEl,
    };
    if (rec) {
      rec.row.classList.add("playing");
      rec.row.classList.remove("paused");
    }

    playerTitle.textContent = track.title;
    playerArtist.textContent = track.artists;
    playerThumb.dataset.fallback = "";
    playerThumb.src = track.cover || PLACEHOLDER_COVER;
    playerCurrentTime.textContent = "0:00";
    playerTotalTime.textContent = "0:30";
    playerProgressFill.style.width = "0%";
    playerEl.classList.remove("hidden");
    setPlayerButton(false);

    audio.src = track.preview;
    audio.load();
    audio.play().catch(onPreviewError);
  }

  audio.addEventListener("play", () => {
    setPlayerButton(true);
    setPreviewBtnIcon(true);
  });

  audio.addEventListener("pause", () => {
    if (audio.ended) return;
    setPlayerButton(false);
    setPreviewBtnIcon(false);
  });

  audio.addEventListener("ended", () => {
    setPlayerButton(false);
    resetPreviewUI();
    playerProgressFill.style.width = "100%";
    playerCurrentTime.textContent = playerTotalTime.textContent;
  });

  audio.addEventListener("timeupdate", () => {
    const duration = isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 30;
    const pct = Math.min(100, (audio.currentTime / duration) * 100);
    playerProgressFill.style.width = `${pct}%`;
    playerCurrentTime.textContent = formatTime(audio.currentTime);
  });

  audio.addEventListener("loadedmetadata", () => {
    if (isFinite(audio.duration) && audio.duration > 0) {
      playerTotalTime.textContent = formatTime(audio.duration);
    }
  });

  audio.addEventListener("error", onPreviewError);

  playerToggleBtn.addEventListener("click", () => {
    if (!audio.getAttribute("src")) return;
    if (audio.paused) audio.play().catch(onPreviewError);
    else audio.pause();
  });

  playerCloseBtn.addEventListener("click", () => stopPreview(true));

  playerProgressBar.addEventListener("click", (ev) => {
    const rect = playerProgressBar.getBoundingClientRect();
    if (!rect.width || !isFinite(audio.duration) || audio.duration <= 0) return;
    const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
    audio.currentTime = ratio * audio.duration;
  });

  playerThumb.addEventListener("error", handleImgError);

  // ------------------------------------------------------------------ //
  // Action progress bar (header)
  // ------------------------------------------------------------------ //

  function showActionProgressFor(els, msg, count, pct, animated, isError = false) {
    if (!els || !els.progress) return;
    els.progress.classList.remove("hidden");
    els.progress.classList.toggle("is-error", Boolean(isError));
    els.msg.textContent = msg;
    els.msg.title = msg;
    els.count.textContent = count || "";
    els.fill.style.width = `${Math.max(0, Math.min(100, pct || 0))}%`;
    els.fill.classList.toggle("animated", Boolean(animated));
    const activeBtn = els.zipBtn || els.singleBtn;
    if (activeBtn) {
      const ratio = animated ? Math.max(0.05, Math.min(1, (pct || 0) / 100)) : 0;
      activeBtn.style.setProperty("--btn-fill", String(ratio));
    }
  }

  // ------------------------------------------------------------------ //
  // Individual track downloads
  // ------------------------------------------------------------------ //

  function markRowDone(rec) {
    rec.busy = false;
    rec.row.classList.remove("busy", "error", "zip-active");
    rec.row.classList.add("done");
    rec.dlBtn.disabled = false;
    rec.dlSpinner.classList.add("hidden");
    rec.dlLabel.textContent = "Done ✓";
    rec.statusEl.textContent = "";
    rec.progressFill.style.width = "100%";
    rec.dlBtn.style.setProperty("--btn-fill", "0");
  }

  function markRowError(rec, msg) {
    rec.busy = false;
    rec.row.classList.remove("busy", "done", "zip-active");
    rec.row.classList.add("error");
    rec.dlBtn.disabled = false;
    rec.dlSpinner.classList.add("hidden");
    rec.dlLabel.textContent = "Retry";
    rec.statusEl.textContent = msg || "Download failed.";
    rec.progressFill.style.width = "0%";
    rec.dlBtn.style.setProperty("--btn-fill", "0");
  }

  function updateRowProgress(rec, job) {
    const pct = Math.max(0, Math.min(100, Math.round((job.progress || 0) * 100)));
    rec.progressFill.style.width = `${Math.max(2, pct)}%`;
    rec.dlBtn.style.setProperty(
      "--btn-fill",
      String(Math.max(0.06, Math.min(1, job.progress || 0)))
    );
    rec.statusEl.textContent = job.message || "Working…";
    const stageLabels = {
      queued: "Queued…",
      searching: "Searching…",
      downloading: "Downloading…",
      converting: "Converting…",
      done: "Finishing…",
    };
    rec.dlLabel.textContent = stageLabels[job.stage] || "Working…";
  }

  async function downloadTrack(rec) {
    if (rec.busy) return;
    rec.busy = true;
    rec.row.classList.remove("error", "done", "zip-active");
    rec.row.classList.add("busy");
    rec.dlBtn.disabled = true;
    rec.dlSpinner.classList.remove("hidden");
    rec.dlLabel.textContent = "Queued…";
    rec.statusEl.textContent = "Queued…";
    rec.progressFill.style.width = "2%";
    rec.dlBtn.style.setProperty("--btn-fill", "0.04");
    rec.row.title = "";

    try {
      const { jobId } = await api("/api/download", { track: rec.track });
      const job = await pollJob(jobId, (j) => updateRowProgress(rec, j));
      if (job.status !== "done") throw new Error(job.error || "Download failed.");
      triggerDownload(`/api/jobs/${job.id}/file`);
      markRowDone(rec);
      toast(`Download started: ${rec.track.artists} — ${rec.track.title}`, "success");
    } catch (err) {
      const msg = (err && err.message) || "Download failed.";
      markRowError(rec, msg);
      toast(msg, "error");
    }
  }

  // ------------------------------------------------------------------ //
  // Single-track result actions
  // ------------------------------------------------------------------ //

  async function startSingle() {
    const entity = state.entity;
    const els = state.actionEls;
    if (!entity || !els || !els.singleBtn || state.single.busy) return;
    const isCurrent = () => state.entity === entity && state.actionEls === els;
    const track = entity.tracks[0];

    state.single.busy = true;
    els.singleBtn.disabled = true;
    els.singleBtn.classList.add("is-busy");
    els.singleIcon.classList.add("hidden");
    els.singleSpinner.classList.remove("hidden");
    els.singleLabel.textContent = "Working…";
    showActionProgressFor(els, "Queued…", "0%", 2, true);

    try {
      const { jobId } = await api("/api/download", { track });
      const job = await pollJob(jobId, (j) => {
        if (!isCurrent()) return;
        showActionProgressFor(
          els,
          j.message || "Working…",
          `${Math.round((j.progress || 0) * 100)}%`,
          (j.progress || 0) * 100,
          j.status === "running"
        );
      });
      if (job.status !== "done") throw new Error(job.error || "Download failed.");
      triggerDownload(`/api/jobs/${job.id}/file`);
      if (isCurrent()) {
        showActionProgressFor(els, "Download ready — check your downloads folder.", "100%", 100, false);
        els.singleLabel.textContent = "Download again";
      }
      toast(`MP3 download started: ${track.artists} — ${track.title}`, "success");
    } catch (err) {
      const msg = (err && err.message) || "Download failed.";
      if (isCurrent()) {
        showActionProgressFor(els, msg, "", 0, false, true);
        els.singleLabel.textContent = "Download MP3";
      }
      toast(msg, "error");
    } finally {
      state.single.busy = false;
      if (isCurrent()) {
        els.singleBtn.disabled = false;
        els.singleBtn.classList.remove("is-busy");
        els.singleBtn.style.setProperty("--btn-fill", "0");
        els.singleIcon.classList.remove("hidden");
        els.singleSpinner.classList.add("hidden");
      }
    }
  }

  // ------------------------------------------------------------------ //
  // ZIP downloads
  // ------------------------------------------------------------------ //

  function updateZipUI(job, entity, els) {
    const total = job.total || entity.tracks.length;
    const pct = Math.round((job.progress || 0) * 100);
    showActionProgressFor(
      els,
      job.stage === "packaging" ? job.message || "Packaging ZIP archive…" : job.message || "Working…",
      `${job.doneCount || 0} / ${total}`,
      pct,
      job.status === "running" && job.stage !== "packaging",
      job.status === "error"
    );

    const completed = new Set(job.completedKeys || []);
    const failed = new Set(job.failedKeys || []);
    const active = new Set(job.activeKeys || []);
    const errorByKey = new Map((job.errors || []).map((e) => [String(e.key), e.error]));

    for (const rec of state.rows) {
      if (rec.busy) continue; // an individual download owns this row
      if (completed.has(rec.key)) {
        markRowDone(rec);
      } else if (failed.has(rec.key)) {
        markRowError(rec, errorByKey.get(rec.key) || "Download failed.");
      } else if (job.status === "running" || job.status === "queued") {
        if (active.has(rec.key)) {
          rec.row.classList.add("zip-active");
          rec.statusEl.textContent = "Downloading… (part of ZIP)";
          rec.dlLabel.textContent = "In ZIP…";
        } else {
          rec.row.classList.remove("done", "error", "zip-active");
          rec.dlLabel.textContent = "Queued";
          rec.statusEl.textContent = "";
          rec.dlBtn.style.setProperty("--btn-fill", "0");
        }
      }
    }

    if (job.status === "done" || job.status === "error") {
      for (const rec of state.rows) {
        if (rec.busy) continue;
        if (!completed.has(rec.key) && !failed.has(rec.key)) {
          rec.row.classList.remove("zip-active");
          rec.dlLabel.textContent = "Download";
          rec.statusEl.textContent = "";
          rec.dlBtn.style.setProperty("--btn-fill", "0");
        }
      }
    }
  }

  async function startZip() {
    const entity = state.entity;
    const els = state.actionEls;
    if (!entity || !els || !els.zipBtn || state.zip.busy) return;
    const isCurrent = () => state.entity === entity && state.actionEls === els;

    state.zip.busy = true;
    els.zipBtn.disabled = true;
    els.zipBtn.classList.add("is-busy");
    els.zipIcon.classList.add("hidden");
    els.zipSpinner.classList.remove("hidden");
    els.zipLabel.textContent = "Building ZIP…";

    for (const rec of state.rows) {
      if (rec.busy) continue;
      rec.row.classList.remove("done", "error", "zip-active");
      rec.dlLabel.textContent = "Queued";
      rec.statusEl.textContent = "";
      rec.progressFill.style.width = "0%";
      rec.dlBtn.style.setProperty("--btn-fill", "0");
    }
    showActionProgressFor(els, "Starting ZIP download…", `0 / ${entity.tracks.length}`, 0, true);

    const zipName =
      (entity.totalPages || 1) > 1
        ? `${entity.name} - Page ${entity.page || 1}`
        : entity.name;
    try {
      const { jobId } = await api("/api/zip", { name: zipName, tracks: entity.tracks });
      const job = await pollJob(jobId, (j) => {
        if (isCurrent()) updateZipUI(j, entity, els);
      });
      if (job.status !== "done") throw new Error(job.error || "ZIP download failed.");

      if (isCurrent()) {
        showActionProgressFor(
          els,
          job.message || "ZIP archive ready",
          `${job.total} / ${job.total}`,
          100,
          false
        );
      }
      triggerDownload(`/api/jobs/${job.id}/file`);

      if (job.errors && job.errors.length) {
        toast(
          `ZIP ready: ${job.total - job.errors.length} of ${job.total} tracks downloaded, ${job.errors.length} failed.`,
          "info"
        );
      } else {
        toast(`ZIP archive ready (${job.total} tracks) — download started.`, "success");
      }
    } catch (err) {
      const msg = (err && err.message) || "ZIP download failed.";
      if (isCurrent()) showActionProgressFor(els, msg, "", 0, false, true);
      toast(msg, "error");
    } finally {
      state.zip.busy = false;
      if (isCurrent()) {
        els.zipBtn.disabled = false;
        els.zipBtn.classList.remove("is-busy");
        els.zipBtn.style.setProperty("--btn-fill", "0");
        els.zipIcon.classList.remove("hidden");
        els.zipSpinner.classList.add("hidden");
        els.zipLabel.textContent =
          (entity.totalPages || 1) > 1
            ? `Download Page ${entity.page || 1} (ZIP)`
            : "Download All (ZIP)";
      }
    }
  }

  // ------------------------------------------------------------------ //
  // Cover download
  // ------------------------------------------------------------------ //

  function downloadCover() {
    const entity = state.entity;
    if (!entity) return;
    if (!entity.cover) {
      toast("No cover art is available for this item.", "info");
      return;
    }
    const name = `${safeName(entity.name)} - cover.jpg`;
    triggerDownload(
      `/api/cover?url=${encodeURIComponent(entity.cover)}&name=${encodeURIComponent(name)}`
    );
    toast("Cover download started.", "success");
  }

  // ------------------------------------------------------------------ //
  // Result rendering
  // ------------------------------------------------------------------ //

  function applyFilter(query) {
    const fe = state.filterEls;
    if (!fe) return;
    const q = query.trim().toLowerCase();
    let visible = 0;
    for (const rec of state.rows) {
      const haystack = `${rec.track.title} ${rec.track.artists}`.toLowerCase();
      const show = !q || haystack.includes(q);
      rec.row.classList.toggle("filtered-out", !show);
      if (show) visible++;
    }
    const paginated = state.entity && (state.entity.totalPages || 1) > 1;
    const suffix = paginated ? " on this page" : "";
    fe.countLabel.textContent = q
      ? `${visible} of ${state.rows.length} tracks${suffix}`
      : `${state.rows.length} tracks${suffix}`;
    fe.emptyEl.classList.toggle("hidden", visible > 0 || state.rows.length === 0);
  }

  function buildRow(track, index) {
    const key = String(index);
    const thumb = el("img", {
      class: "track-thumb",
      src: track.cover || PLACEHOLDER_COVER,
      alt: "",
      loading: "lazy",
    });
    thumb.addEventListener("error", handleImgError);

    const hasPreview = Boolean(track.preview);
    const lazyPreview = !hasPreview && track.previewKnown === false;
    const playBtn = el("button", {
      class: "icon-btn js-play",
      type: "button",
      title: hasPreview || lazyPreview ? "Play 30s preview" : "No preview available",
      "aria-label": `Play preview of ${track.title}`,
      disabled: !hasPreview && !lazyPreview,
      html: svgPlay,
    });

    const dlSpinner = el("span", { class: "spinner mini hidden" });
    const dlLabel = el("span", { class: "js-dl-label", text: "Download" });
    const dlBtn = el("button", {
      class: "btn-row js-download",
      type: "button",
      title: "Download MP3 (320 kbps)",
      "aria-label": `Download ${track.title}`,
    }, [dlSpinner, dlLabel]);

    const statusEl = el("div", { class: "track-status" });
    const progressFill = el("div", { class: "track-progress-fill" });
    const progressEl = el("div", { class: "track-progress" }, [progressFill]);

    const displayNumber = track.trackNumber || index + 1;
    const idxEl = el("div", { class: "track-index" }, [
      el("span", { class: "idx-num", text: String(displayNumber) }),
      el("span", { class: "eq-bars", "aria-hidden": "true" }, [el("i"), el("i"), el("i")]),
    ]);

    const row = el("div", { class: "track-row", dataset: { key } }, [
      idxEl,
      thumb,
      el("div", { class: "track-info" }, [
        el("div", { class: "track-title-line" }, [
          el("span", { class: "track-title", text: track.title, title: track.title }),
        ]),
        el("div", { class: "track-artist", text: track.artists }),
        statusEl,
        progressEl,
      ]),
      el("div", { class: "track-duration", text: formatTime((track.durationMs || 0) / 1000) }),
      el("div", { class: "track-actions" }, [playBtn, dlBtn]),
    ]);

    const enterDelay = Math.min(index, 12) * 26;
    row.style.setProperty("--row-delay", `${enterDelay}ms`);
    row.classList.add("row-in");
    setTimeout(() => row.classList.remove("row-in"), enterDelay + 640);

    const rec = {
      key,
      index,
      track,
      row,
      playBtn,
      dlBtn,
      dlLabel,
      dlSpinner,
      statusEl,
      progressEl,
      progressFill,
      thumb,
      busy: false,
    };
    playBtn.addEventListener("click", () => {
      if (!track.preview && track.previewKnown === false) requestPreview(track, playBtn, key);
      else togglePreview(track, playBtn, key);
    });
    dlBtn.addEventListener("click", () => downloadTrack(rec));
    state.rows.push(rec);
    state.rowByKey.set(key, rec);
    return row;
  }

  function buildPager(entity) {
    const totalPages = entity.totalPages || 1;
    if (totalPages <= 1) return null;
    const page = entity.page || 1;
    const tracks = Array.isArray(entity.tracks) ? entity.tracks : [];
    const pageSize = entity.pageSize || 100;
    const total = entity.totalTracks || entity.trackCount || tracks.length;
    const start = tracks.length ? (page - 1) * pageSize + 1 : 0;
    const end = tracks.length ? start + tracks.length - 1 : 0;

    const prevBtn = el(
      "button",
      {
        class: "pager-btn",
        type: "button",
        disabled: page <= 1,
        "aria-label": "Previous page of tracks",
      },
      [el("span", { class: "btn-ico", html: svgChevronLeft }), el("span", { text: "Previous" })]
    );
    prevBtn.addEventListener("click", () => changePage(page - 1));

    const nextBtn = el(
      "button",
      {
        class: "pager-btn pager-btn-next",
        type: "button",
        disabled: page >= totalPages,
        "aria-label": "Next page of tracks",
      },
      [el("span", { text: "Next" }), el("span", { class: "btn-ico", html: svgChevronRight })]
    );
    nextBtn.addEventListener("click", () => changePage(page + 1));

    const dots = [];
    if (totalPages <= 7) {
      for (let p = 1; p <= totalPages; p++) {
        const dot = el("button", {
          class: `pager-dot${p === page ? " is-current" : ""}`,
          type: "button",
          "aria-label": `Go to page ${p}`,
          "aria-current": p === page ? "page" : null,
          text: String(p),
        });
        dot.addEventListener("click", () => changePage(p));
        dots.push(dot);
      }
    }

    const info = el("div", { class: "pager-info" }, [
      el("div", { class: "pager-main", text: `Page ${page} of ${totalPages}` }),
      el("div", { class: "pager-sub", text: `Tracks ${start}–${end} of ${total}` }),
    ]);
    const center = el("div", { class: "pager-center" }, [
      info,
      dots.length ? el("div", { class: "pager-dots" }, dots) : null,
    ]);
    return el("nav", { class: "pager", "aria-label": "Playlist pages" }, [prevBtn, center, nextBtn]);
  }

  async function changePage(targetPage) {
    const entity = state.entity;
    if (!entity || state.pageBusy) return;
    const totalPages = entity.totalPages || 1;
    if (targetPage < 1 || targetPage > totalPages || targetPage === (entity.page || 1)) return;
    if (state.zip.busy || state.single.busy || state.rows.some((r) => r.busy)) {
      toast("Wait for the current download to finish before switching pages.", "info");
      return;
    }
    state.pageBusy = true;
    const seq = ++state.resolveSeq;
    stopPreview(true);
    showSkeleton(true);
    try {
      const data = await api("/api/playlist-page", { id: entity.id, page: targetPage });
      if (seq !== state.resolveSeq) return;
      showSkeleton(false, false);
      renderResult(data);
      const start = data.tracks.length ? (data.page - 1) * (data.pageSize || 100) + 1 : 0;
      const end = data.tracks.length ? start + data.tracks.length - 1 : 0;
      toast(`Page ${data.page} of ${data.totalPages} loaded — tracks ${start}–${end}`, "success");
      resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      if (seq === state.resolveSeq) {
        showSkeleton(false);
        toast((err && err.message) || "Could not load that playlist page.", "error");
      }
    } finally {
      if (seq === state.resolveSeq) state.pageBusy = false;
    }
  }

  function renderResult(entity) {
    stopPreview(true);
    state.entity = entity;
    state.rows = [];
    state.rowByKey = new Map();
    state.filterEls = null;
    state.actionEls = null;
    state.zip.busy = false;
    state.single.busy = false;

    const tracks = Array.isArray(entity.tracks) ? entity.tracks : [];
    const page = entity.page || 1;
    const totalPages = entity.totalPages || 1;
    const totalTracks = Number.isFinite(entity.totalTracks) ? entity.totalTracks : tracks.length;
    const paginated = totalPages > 1;
    const isCollection = !(entity.type === "track" && tracks.length === 1);
    const typeLabel =
      { track: "Track", album: "Album", playlist: "Playlist", artist: "Artist" }[entity.type] ||
      "Collection";

    // Cover
    const coverImg = el("img", {
      class: "result-cover",
      alt: "",
      src: entity.cover || PLACEHOLDER_COVER,
    });
    coverImg.addEventListener("error", handleImgError);
    const coverWrap = el("div", { class: "result-cover-wrap" }, [
      coverImg,
      el("span", { class: "type-badge", text: typeLabel }),
    ]);

    // Meta line
    const bits = [typeLabel];
    if (entity.type === "track") {
      if (tracks.length && tracks[0].durationMs) {
        bits.push(formatTime(tracks[0].durationMs / 1000));
      }
    } else {
      bits.push(`${totalTracks} track${totalTracks === 1 ? "" : "s"}`);
      if (paginated) {
        bits.push(`Page ${page} of ${totalPages}`);
      } else {
        const totalMs =
          entity.durationMs || tracks.reduce((sum, t) => sum + (t.durationMs || 0), 0);
        if (totalMs > 0) bits.push(formatLongDuration(totalMs));
      }
    }
    const metaLine = el("div", { class: "result-type-line" });
    bits.forEach((bit, i) => {
      if (i > 0) metaLine.append(el("span", { class: "sep", text: "•" }));
      metaLine.append(el("span", { text: bit }));
    });

    // Action buttons
    const els = {};
    const actionButtons = [];

    if (isCollection) {
      const zipIcon = el("span", { class: "btn-ico", html: svgDownload });
      const zipSpinner = el("span", { class: "spinner hidden" });
      const zipLabel = el("span", {
        text: paginated ? `Download Page ${page} (ZIP)` : "Download All (ZIP)",
      });
      const zipBtn = el(
        "button",
        { class: "btn-primary btn-action btn-zip", type: "button" },
        [zipIcon, zipSpinner, zipLabel]
      );
      zipBtn.addEventListener("click", startZip);
      Object.assign(els, { zipBtn, zipIcon, zipSpinner, zipLabel });
      actionButtons.push(zipBtn);
    } else {
      const singleIcon = el("span", { class: "btn-ico", html: svgDownload });
      const singleSpinner = el("span", { class: "spinner hidden" });
      const singleLabel = el("span", { text: "Download MP3" });
      const singleBtn = el(
        "button",
        { class: "btn-primary btn-action", type: "button", disabled: !tracks.length },
        [singleIcon, singleSpinner, singleLabel]
      );
      singleBtn.addEventListener("click", startSingle);
      Object.assign(els, { singleBtn, singleIcon, singleSpinner, singleLabel });
      actionButtons.push(singleBtn);
    }

    const coverBtn = el(
      "button",
      {
        class: "btn-ghost btn-action",
        type: "button",
        disabled: !entity.cover,
        title: "Download the 640×640 cover as a JPEG",
      },
      [el("span", { class: "btn-ico", html: svgImage }), el("span", { text: "Download Cover (HD)" })]
    );
    coverBtn.addEventListener("click", downloadCover);
    actionButtons.push(coverBtn);

    if (!isCollection && tracks.length) {
      const track = tracks[0];
      const prevLabel = el("span", { text: "Preview 30s" });
      const prevBtn = el(
        "button",
        {
          class: "btn-ghost btn-action",
          type: "button",
          disabled: !track.preview,
          title: track.preview ? "Play the 30-second Spotify preview" : "No preview available",
        },
        [el("span", { class: "btn-ico", html: svgPlay }), prevLabel]
      );
      prevBtn.addEventListener("click", () => togglePreview(track, prevBtn, "single", prevLabel));
      actionButtons.push(prevBtn);
    }

    // Header progress bar
    const progressMsg = el("span", { class: "action-progress-msg" });
    const progressCount = el("span", { class: "action-progress-count" });
    const progressFill = el("div", { class: "bar-fill" });
    const progressEl = el("div", { class: "action-progress hidden" }, [
      el("div", { class: "action-progress-top" }, [progressMsg, progressCount]),
      el("div", { class: "bar" }, [progressFill]),
    ]);
    Object.assign(els, {
      progress: progressEl,
      msg: progressMsg,
      count: progressCount,
      fill: progressFill,
    });
    state.actionEls = els;

    const partialNote = entity.partial
      ? el("div", {
          class: "result-note",
          text: "Only the first 100 tracks could be loaded right now — try again in a moment for the rest.",
        })
      : null;

    const meta = el("div", { class: "result-meta" }, [
      metaLine,
      el("h2", { class: "result-title", text: entity.name }),
      entity.artist ? el("div", { class: "result-artist", text: entity.artist }) : null,
      el("div", { class: "result-actions" }, actionButtons),
      progressEl,
      partialNote,
    ]);

    const card = el("div", { class: "result-card" }, [
      el("div", { class: "result-head" }, [coverWrap, meta]),
    ]);

    if (isCollection) {
      const filterInput = el("input", {
        class: "filter-input",
        type: "text",
        placeholder: "Filter tracks by title or artist…",
        "aria-label": "Filter tracks",
      });
      const countLabel = el("span", {
        class: "track-filter-count",
        text: `${tracks.length} tracks${paginated ? " on this page" : ""}`,
      });
      const toolbar = el("div", { class: "track-toolbar" }, [
        el("div", { class: "filter-wrapper" }, [
          el("span", { class: "filter-ico", html: svgSearch }),
          filterInput,
        ]),
        countLabel,
      ]);
      const list = el("div", { class: "track-list" });
      for (let i = 0; i < tracks.length; i++) list.append(buildRow(tracks[i], i));
      const emptyEl = el("div", {
        class: "track-empty hidden",
        text: "No tracks match your filter.",
      });
      state.filterEls = { countLabel, emptyEl };
      filterInput.addEventListener("input", () => applyFilter(filterInput.value));
      const topPager = buildPager(entity);
      const bottomPager = buildPager(entity);
      const parts = [toolbar, topPager, list, emptyEl, bottomPager].filter(Boolean);
      card.append(...parts);
    }

    resultSkeleton.classList.add("hidden");
    resultSection.replaceChildren(card);
    resultSection.classList.remove("hidden");
  }

  // ------------------------------------------------------------------ //
  // Background sparkles + scroll reveal
  // ------------------------------------------------------------------ //

  function initSparkles() {
    const wrap = $("#bg-sparkles");
    if (!wrap) return;
    for (let i = 0; i < 11; i++) {
      const spark = document.createElement("span");
      spark.className = i % 3 === 0 ? "spark spark-strong" : "spark";
      const size = 9 + ((i * 5) % 15);
      const left = (i * 41 + 5) % 94;
      const top = (i * 29 + 7) % 92;
      const duration = 4.5 + ((i * 3) % 5);
      const delay = -((i * 7) % 9);
      spark.style.left = `${left}%`;
      spark.style.top = `${top}%`;
      spark.style.width = `${size}px`;
      spark.style.height = `${size}px`;
      spark.style.setProperty("--spark-dur", `${duration}s`);
      spark.style.setProperty("--spark-delay", `${delay}s`);
      spark.style.setProperty("--spark-drift", `${((i % 3) - 1) * 16}px`);
      wrap.appendChild(spark);
    }
  }

  function initReveal() {
    if (!("IntersectionObserver" in window)) return;
    const targets = document.querySelectorAll(
      ".section-title, .feature-card, .step-card, .faq-item"
    );
    if (!targets.length) return;
    document
      .querySelectorAll(".features-grid, .steps-grid, .faq-accordion")
      .forEach((group) => {
        Array.from(group.children).forEach((child, i) => {
          child.style.setProperty("--reveal-delay", `${Math.min(i, 6) * 55}ms`);
        });
      });
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add("revealed");
          io.unobserve(entry.target);
        }
      },
      { rootMargin: "0px 0px -6% 0px", threshold: 0.06 }
    );
    targets.forEach((node) => {
      node.classList.add("will-reveal");
      io.observe(node);
    });
  }

  // Initial state
  initTheme();
  syncClearButton();
  setPlayerButton(false);
  initSparkles();
  initReveal();

  // Returning to the page with an old audio element should never auto-play
  window.addEventListener("pageshow", () => {
    if (audio.paused) setPlayerButton(false);
  });
})();
