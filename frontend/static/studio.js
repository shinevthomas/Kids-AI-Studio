(() => {
  const S = {
    view: "overview",
    filter: "all",
    search: "",
    episodes: [],
    trends: [],
    epHash: "",
    playerIdx: -1,
    kitIdx: -1,
    scriptEpId: null,
    scriptData: null
  };

  const META = {
    overview: ["Production Desk", "Plan stories, monitor active renders, and launch episodes"],
    episodes: ["Episode Library", "Filter, watch 16:9 / 9:16 exports, and copy YouTube kits"],
    stage: ["Stage & Branding Lab", "Tune Kids Studio watermark, character framing, and live preview"],
    settings: ["Show & Autopilot", "Configure cast, voices, episode duration, and daily schedule"],
    trends: ["Trend Radar", "Fresh YouTube + Gemini kids story ideas ready to queue"]
  };

  let toastTimer = null;
  const $ = (id) => document.getElementById(id);
  const on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(msg) {
    const el = $("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
  }

  function fmtHr(h) {
    const hr = Math.max(0, Math.min(23, Number(h) || 0));
    return (hr % 12 || 12) + ":00 " + (hr >= 12 ? "PM" : "AM");
  }

  function switchView(name) {
    if (!META[name]) return;
    S.view = name;
    document.querySelectorAll(".nav-item[data-view]").forEach((el) => {
      el.classList.toggle("active", el.dataset.view === name);
    });
    document.querySelectorAll(".view").forEach((el) => {
      el.classList.toggle("active", el.id === "view-" + name);
    });
    if ($("pageTitle")) $("pageTitle").textContent = META[name][0];
    if ($("pageSubtitle")) $("pageSubtitle").textContent = META[name][1];
    if (name === "stage") refreshStageImg();
  }

  function epCard(ep, idx) {
    const thumb = ep.thumbnail_path || (ep.video_path ? ep.video_path.replace(/[^/]+$/, "thumbnail.jpg") : "");
    const key = ep.status === "ready" ? (ep.id + "_" + (ep.video_path || "").length) : Date.now();
    let html = '<article class="ep-card ' + (ep.status === "generating" ? "generating" : "") + '">';
    html += '<div class="ep-grid ' + (thumb ? "" : "no-thumb") + '">';
    if (thumb) {
      html += '<div class="thumb-box" data-action="watch-ep" data-idx="' + idx + '" data-mode="full">';
      html += '<img src="' + esc(thumb) + '?t=' + key + '" alt="Thumb" onerror="this.parentElement.hidden=true" />';
      if (ep.video_path) html += '<div class="thumb-overlay"><div class="play-btn">&#9654;</div></div>';
      html += '</div>';
    }
    html += '<div><div class="ep-head"><div class="ep-title">' + esc(ep.title || ep.topic) + '</div>';
    html += '<span class="badge ' + esc(ep.status) + '">' + esc(ep.status) + '</span></div>';
    html += '<div class="ep-meta"><span>' + esc(ep.scheduled_date) + '</span><span>' + esc(ep.progress_text) + '</span></div>';
    if (ep.status === "generating") html += '<div class="shimmer-bar"><div class="shimmer-fill"></div></div>';
    if (ep.moral) html += '<div class="ep-moral"><strong>Moral:</strong> ' + esc(ep.moral) + '</div>';
    if (ep.error_msg) html += '<div class="ep-err">' + esc(ep.error_msg) + '</div>';
    html += '<div class="ep-actions">';
    if (ep.status !== "generating") {
      html += '<button type="button" class="btn sm success" data-action="generate-ep" data-id="' + ep.id + '">';
      html += (ep.status === "ready" ? "Re-Generate" : "Generate") + '</button>';
      if (ep.status === "planned") {
        html += '<button type="button" class="btn sm ghost" data-action="gen-script" data-id="' + ep.id + '">Draft Script</button>';
      }
      html += '<button type="button" class="btn sm ghost" data-action="open-script" data-id="' + ep.id + '">Script / Dub</button>';
    }
    if (ep.video_path) html += '<button type="button" class="btn sm" data-action="watch-ep" data-idx="' + idx + '" data-mode="full">16:9 Video</button>';
    if (ep.short_path) html += '<button type="button" class="btn sm ghost" data-action="watch-ep" data-idx="' + idx + '" data-mode="short">9:16 Short</button>';
    if (ep.video_path) html += '<button type="button" class="btn sm ghost" data-action="open-kit" data-idx="' + idx + '">Upload Kit</button>';
    if (ep.youtube_video_id) html += '<a class="btn sm ghost" href="https://youtu.be/' + esc(ep.youtube_video_id) + '" target="_blank">YT Live</a>';
    if (thumb) html += '<a class="btn sm ghost" href="' + esc(thumb) + '" download="episode_' + ep.id + '_thumbnail.jpg">Thumb</a>';
       if (ep.video_path) html += '<a class="btn sm ghost" href="' + esc(ep.video_path.replace(/[^/]+$/, "short_thumbnail.jpg")) + '" download="episode_' + ep.id + '_short_cover.jpg">9:16 Cover</a>';
    html += '<button type="button" class="btn sm danger" data-action="delete-ep" data-id="' + ep.id + '">Delete</button>';
    html += '</div></div></div></article>';
    return html;
  }

  function renderEpisodes() {
    const eps = S.episodes;
    const ready = eps.filter((e) => e.status === "ready").length;
    const gen = eps.filter((e) => e.status === "generating").length;
    const planned = eps.filter((e) => e.status === "planned").length;

    if ($("kpiTotal")) $("kpiTotal").textContent = eps.length;
    if ($("kpiReady")) $("kpiReady").textContent = ready;
    if ($("kpiActive")) $("kpiActive").textContent = gen + planned;
    if ($("kpiActiveSub")) $("kpiActiveSub").textContent = gen ? (gen + " rendering now") : (planned + " queued");
    if ($("navCountEpisodes")) $("navCountEpisodes").textContent = eps.length;

    if ($("recentEpisodesList")) {
      $("recentEpisodesList").innerHTML = eps.length
        ? eps.slice(0, 4).map((ep, i) => epCard(ep, i)).join("")
        : '<div class="empty-box">No episodes yet. Queue your first story above!</div>';
    }

    const q = S.search.trim().toLowerCase();
    const list = eps
      .map((ep, i) => ({ ep: ep, i: i }))
      .filter((x) => S.filter === "all" || x.ep.status === S.filter)
      .filter((x) => !q || ((x.ep.title || "") + " " + (x.ep.topic || "") + " " + (x.ep.moral || "")).toLowerCase().includes(q));

    if ($("allEpisodesList")) {
      $("allEpisodesList").innerHTML = list.length
        ? list.map((x) => epCard(x.ep, x.i)).join("")
        : '<div class="empty-box">No matching episodes found.</div>';
    }
  }

  async function loadEpisodes(force) {
    try {
      const r = await fetch("/api/episodes");
      if (!r.ok) return;
      const list = await r.json();
      const h = JSON.stringify(list);
      if (!force && h === S.epHash) return;
      S.epHash = h;
      S.episodes = list;
      renderEpisodes();
    } catch (e) { console.error(e); }
  }

  async function addEpisode(customTopic) {
    const topic = String(customTopic != null ? customTopic : ($("topicInput") ? $("topicInput").value : "")).trim();
    const scheduled_date = $("dateInput") ? $("dateInput").value : "";
    if (!topic) return toast("Type a story idea first!");
    const r = await fetch("/api/episodes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic: topic, scheduled_date: scheduled_date })
    });
    if (!r.ok) return toast("Could not add episode.");
    if (customTopic == null && $("topicInput")) $("topicInput").value = "";
    toast("Episode queued!");
    loadEpisodes(true);
  }

  function renderTrends() {
    if ($("navCountTrends")) $("navCountTrends").textContent = S.trends.length;
    const card = (t, i) =>
      '<div class="trend-card"><div class="trend-title">' + esc(t.title) +
      '</div><div class="trend-foot"><span class="trend-tag">' + esc(t.source) +
      '</span><button type="button" class="btn sm ghost" data-action="queue-trend" data-idx="' +
      i + '">+ Queue</button></div></div>';
    const empty = '<div class="empty-box">Click Refresh to fetch fresh story ideas.</div>';
    if ($("overviewTrendsList")) $("overviewTrendsList").innerHTML = S.trends.length ? S.trends.slice(0, 4).map(card).join("") : empty;
    if ($("fullTrendsList")) $("fullTrendsList").innerHTML = S.trends.length ? S.trends.map(card).join("") : empty;
  }

  async function loadTrends() {
    try {
      const r = await fetch("/api/trends");
      if (r.ok) { S.trends = await r.json(); renderTrends(); }
    } catch (e) { console.error(e); }
  }

  function updateEstimators() {
    if (!$("numScenes") || !$("runHour")) return;
    const n = Math.max(2, Number($("numScenes").value) || 2);
    const imgs = n + 1;
    const pct = Math.min(100, Math.round((imgs / 40) * 100));
    if ($("sceneHint")) $("sceneHint").textContent = "~" + (n * 0.5).toFixed(1) + " min episode | " + imgs + " Flux images";
    if ($("hourHint")) $("hourHint").textContent = "Runs daily at " + fmtHr($("runHour").value);
    if ($("neuronsBarFill")) $("neuronsBarFill").style.width = pct + "%";
    if ($("neuronsLabel")) $("neuronsLabel").textContent = imgs + " Flux images / episode (~" + pct + "% of daily free Neurons)";
  }

  function syncCast() {
    if (!$("charBible")) return;
    const txt = ($("charBible").value || "").toLowerCase();
    const kids = ["aarav", "diya", "human", "indian kids"].some((k) => txt.includes(k));
    if ($("castKids")) $("castKids").classList.toggle("active", kids);
    if ($("castAnimals")) $("castAnimals").classList.toggle("active", !kids);
  }

  async function loadSettings() {
    try {
      const r = await fetch("/api/settings");
      if (!r.ok) return;
      const s = await r.json();
      if ($("charBible")) $("charBible").value = s.character_bible || "";
      if ($("voiceName")) $("voiceName").value = s.voice_name || "en-US-AvaMultilingualNeural";
      if ($("renderMode")) $("renderMode").value = s.render_mode || "2d";
      if ($("numScenes")) $("numScenes").value = s.num_scenes != null ? s.num_scenes : 10;
      if ($("runHour")) $("runHour").value = s.daily_run_hour != null ? s.daily_run_hour : 19;
      if ($("autoEnabled")) $("autoEnabled").checked = Boolean(s.auto_enabled);
      syncCast();
      updateEstimators();
      const lbl = s.auto_enabled ? fmtHr(s.daily_run_hour) : "Paused";
      if ($("kpiAuto")) $("kpiAuto").textContent = lbl;
      if ($("kpiAutoSub")) $("kpiAutoSub").textContent = s.auto_enabled ? (s.num_scenes + " scenes (~" + (s.num_scenes * 0.5).toFixed(1) + " min)") : "Disabled in Autopilot";
      if ($("sidebarAutoStatus")) $("sidebarAutoStatus").textContent = s.auto_enabled ? ("Daily autopilot at " + lbl) : "Daily autopilot paused";
    } catch (e) { console.error(e); }
  }

  async function saveSettings() {
    const body = {
      character_bible: $("charBible").value,
      voice_name: $("voiceName").value,
      num_scenes: Number($("numScenes").value),
      daily_run_hour: Number($("runHour").value),
      auto_enabled: $("autoEnabled").checked,
      render_mode: $("renderMode") ? $("renderMode").value : "2d"
    };
    const r = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (r.ok) { toast("Studio settings saved!"); loadSettings(); }
    else toast("Failed to save settings.");
  }

  function syncLab() {
    if ($("valScale")) $("valScale").textContent = Number($("cfgScale").value).toFixed(2) + "x";
    if ($("valYOffset")) $("valYOffset").textContent = $("cfgYOffset").value + " px";
    if ($("valXInset")) $("valXInset").textContent = $("cfgXInset").value + " px";
    if ($("valWideZoom")) $("valWideZoom").textContent = Number($("cfgWideZoom").value).toFixed(2) + "x";
    if ($("valSpeakerZoom")) $("valSpeakerZoom").textContent = Number($("cfgSpeakerZoom").value).toFixed(2) + "x";
  }

  function refreshStageImg() {
    const img = $("labStageImg");
    if (img) img.src = "/output/stage_preview.jpg?t=" + Date.now();
  }

  async function loadStudioCfg() {
    try {
      const r = await fetch("/api/studio-config");
      if (!r.ok) return;
      const c = await r.json();
      if ($("cfgIntroBadge")) $("cfgIntroBadge").value = c.intro_badge != null ? c.intro_badge : "KIDS STUDIO";
      if ($("cfgOutroHeading")) $("cfgOutroHeading").value = c.outro_heading != null ? c.outro_heading : "THANKS FOR WATCHING KIDS STUDIO!";
      if ($("cfgOutroCta")) $("cfgOutroCta").value = c.outro_cta != null ? c.outro_cta : "LIKE • SHARE • SUBSCRIBE";
      if ($("cfgWatermarkText")) $("cfgWatermarkText").value = c.watermark_text != null ? c.watermark_text : "Kids Studio";
      if ($("cfgScale")) $("cfgScale").value = c.character_scale != null ? c.character_scale : 1.0;
      if ($("cfgYOffset")) $("cfgYOffset").value = c.character_y_offset != null ? c.character_y_offset : 0;
      if ($("cfgXInset")) $("cfgXInset").value = c.character_x_inset != null ? c.character_x_inset : 0;
      if ($("cfgWideZoom")) $("cfgWideZoom").value = c.wide_zoom != null ? c.wide_zoom : 1.03;
      if ($("cfgSpeakerZoom")) $("cfgSpeakerZoom").value = c.speaker_zoom != null ? c.speaker_zoom : 1.28;
      syncLab();
      refreshStageImg();
    } catch (e) { console.error(e); }
  }

  async function saveStage(grid) {
    if ($("labStageStatus")) $("labStageStatus").textContent = "Rendering live stage preview...";
    const body = {
      intro_badge: $("cfgIntroBadge").value,
      outro_heading: $("cfgOutroHeading").value,
      outro_cta: $("cfgOutroCta").value,
      watermark_text: $("cfgWatermarkText").value,
      character_scale: Number($("cfgScale").value),
      character_y_offset: Number($("cfgYOffset").value),
      character_x_inset: Number($("cfgXInset").value),
      wide_zoom: Number($("cfgWideZoom").value),
      speaker_zoom: Number($("cfgSpeakerZoom").value)
    };
    const sr = await fetch("/api/studio-config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (!sr.ok) {
      if ($("labStageStatus")) $("labStageStatus").textContent = "Save failed.";
      return toast("Could not save config.");
    }
    const pr = await fetch("/api/stage-preview?grid=" + (grid ? "true" : "false"), { method: "POST" });
    if (pr.ok) {
      refreshStageImg();
      if ($("labStageStatus")) $("labStageStatus").textContent = grid ? "Grid preview updated!" : "Live preview updated!";
      toast("Stage & branding updated!");
    } else if ($("labStageStatus")) {
      $("labStageStatus").textContent = "Config saved (preview error).";
    }
  }

  function openPlayer(idx, mode) {
    const ep = S.episodes[idx];
    if (!ep) return;
    S.playerIdx = idx;
    const src = mode === "short" ? ep.short_path : ep.video_path;
    if (!src) return toast("Video not ready yet.");
    $("playerTitle").textContent = (ep.title || ep.topic) + (mode === "short" ? " (9:16 Short)" : " (16:9 Episode)");
    $("downloadLink").href = src;
    $("switchFullBtn").classList.toggle("gold", mode === "full");
    $("switchShortBtn").classList.toggle("gold", mode === "short");
    $("switchShortBtn").style.display = ep.short_path ? "inline-flex" : "none";
    const v = $("mainVideo");
    v.src = src + "?t=" + Date.now();
    $("playerModal").classList.add("open");
    v.play().catch(() => {});
  }

  function closePlayer() {
    const v = $("mainVideo");
    if (!v) return;
    v.pause();
    v.removeAttribute("src");
    v.load();
    $("playerModal").classList.remove("open");
  }

  async function openKit(idx) {
    const ep = S.episodes[idx];
    if (!ep || !ep.video_path) return;
    S.kitIdx = idx;
    const url = ep.video_path.replace(/[^/]+$/, "youtube_kit.json");
    let d = {
      youtube_title: (ep.title || ep.topic) + " | Kids Studio",
      youtube_description: "Watch " + (ep.title || ep.topic) + "!\n\nMoral: " + (ep.moral || "Kindness and friendship.") + "\n\n#KidsStudio",
      youtube_tags: "kids cartoon, moral stories for kids, 2d cartoon",
      shorts_caption: (ep.title || ep.topic) + "! #KidsStudio #Shorts"
    };
    try { const r = await fetch(url + "?t=" + Date.now()); if (r.ok) d = await r.json(); } catch (_) {}
    $("kitHeading").textContent = ep.title || ep.topic;
    $("kitTitle").value = d.youtube_title || "";
    $("kitDesc").value = d.youtube_description || "";
    $("kitTags").value = d.youtube_tags || "";
    $("kitShorts").value = d.shorts_caption || "";
    if ($("ytStatusText")) {
      try {
        const sr = await fetch("/api/youtube/status");
        const st = sr.ok ? await sr.json() : {};
        if (ep.youtube_video_id) {
          $("ytStatusText").textContent = "Uploaded! Video ID: " + ep.youtube_video_id;
        } else if (st.ready) {
          $("ytStatusText").textContent = st.authenticated ? "YouTube API ready (authenticated)." : "client_secrets.json found — first upload opens Google sign-in.";
        } else {
          $("ytStatusText").textContent = "Place client_secrets.json in project root to enable direct YouTube uploads.";
        }
      } catch (_) {}
    }
    $("kitDrawer").classList.add("open");
  }

  async function uploadYouTube() {
    const ep = S.episodes[S.kitIdx];
    if (!ep) return;
    const privacy = $("ytPrivacy") ? $("ytPrivacy").value : "private";
    toast("Uploading to YouTube (" + privacy + ")...");
    if ($("ytStatusText")) $("ytStatusText").textContent = "Uploading episode & Short...";
    const r = await fetch("/api/episodes/" + ep.id + "/youtube-upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ privacy: privacy, include_short: true })
    });
    const res = await r.json().catch(() => ({}));
    if (r.ok) {
      toast("Uploaded to YouTube!");
      if ($("ytStatusText")) $("ytStatusText").textContent = "Uploaded! Video ID: " + res.video_id;
      loadEpisodes(true);
    } else {
      const msg = res.detail || "YouTube upload failed.";
      if ($("ytStatusText")) $("ytStatusText").textContent = msg;
      toast(msg);
    }
  }

  async function openScript(epId) {
    const r = await fetch("/api/episodes/" + epId + "/script");
    if (!r.ok) return toast("No script yet — click Draft Script or Generate first!");
    const sc = await r.json();
    S.scriptEpId = epId;
    S.scriptData = sc;
    $("scriptModalTitle").textContent = "Script Editor — Ep #" + epId;
    let html = '<label style="margin-top:0;">Episode Title</label><input id="scTitle" value="' + esc(sc.title || "") + '" />';
    html += '<label>Moral</label><input id="scMoral" value="' + esc(sc.moral || "") + '" />';
    (sc.scenes || []).forEach((scene, sIdx) => {
      html += '<div class="card" style="margin-top:12px; padding:12px;">';
      html += '<div class="card-head" style="margin-bottom:8px;"><strong>Scene ' + (sIdx + 1) + ' (' + esc(scene.set_location || "outdoor") + ' • ' + esc(scene.scene_action || "walking") + ')</strong>';
      html += '<button type="button" class="btn sm ghost" data-action="regen-scene" data-scene="' + (sIdx + 1) + '">↻ Re-render Scene ' + (sIdx + 1) + '</button></div>';
      (scene.dialogue || []).forEach((line, lIdx) => {
        html += '<div style="display:grid; grid-template-columns:110px 1fr; gap:8px; margin-bottom:6px; align-items:center;">';
        html += '<span class="mono" style="font-size:12px; color:var(--cyan);">' + esc(line.character_name || line.speaker) + ' (' + esc(line.emotion || "cheerful") + ')</span>';
        html += '<input class="sc-line-input" data-s="' + sIdx + '" data-l="' + lIdx + '" value="' + esc(line.text || "") + '" />';
        html += '</div>';
      });
      html += '</div>';
    });
    $("scriptEditorBody").innerHTML = html;
    $("scriptModal").classList.add("open");
  }

  async function saveScript() {
    if (!S.scriptData || !S.scriptEpId) return;
    S.scriptData.title = $("scTitle").value;
    S.scriptData.moral = $("scMoral").value;
    document.querySelectorAll(".sc-line-input").forEach((inp) => {
      const s = Number(inp.dataset.s), l = Number(inp.dataset.l);
      if (S.scriptData.scenes[s] && S.scriptData.scenes[s].dialogue[l]) {
        S.scriptData.scenes[s].dialogue[l].text = inp.value;
      }
    });
    const r = await fetch("/api/episodes/" + S.scriptEpId + "/script", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(S.scriptData)
    });
    if (r.ok) { toast("Script saved! Click Generate or Re-render Scene."); loadEpisodes(true); }
    else toast("Failed to save script.");
  }

  async function regenScene(sceneNum) {
    if (!S.scriptEpId) return;
    await saveScript();
    const r = await fetch("/api/episodes/" + S.scriptEpId + "/scenes/" + sceneNum + "/regenerate", { method: "POST" });
    if (r.ok) {
      $("scriptModal").classList.remove("open");
      toast("Re-rendering Scene " + sceneNum + "...");
      loadEpisodes(true);
    }
  }

  async function dubEpisode() {
    if (!S.scriptEpId) return;
    const voice_name = $("dubVoiceSelect") ? $("dubVoiceSelect").value : "hi-IN-SwaraNeural";
    const r = await fetch("/api/episodes/" + S.scriptEpId + "/dub", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voice_name })
    });
    if (r.ok) {
      $("scriptModal").classList.remove("open");
      toast("Dubbing started!");
      loadEpisodes(true);
    }
  }

  async function copyTxt(txt, btn) {
    try { await navigator.clipboard.writeText(txt); }
    catch (_) {
      const ta = document.createElement("textarea");
      ta.value = txt;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    if (btn) {
      const o = btn.textContent;
      btn.textContent = "Copied!";
      setTimeout(() => { btn.textContent = o; }, 1400);
    }
    toast("Copied to clipboard!");
  }

  function loadAll(force) {
    loadEpisodes(force);
    loadTrends();
    loadSettings();
    loadStudioCfg();
  }

  document.addEventListener("DOMContentLoaded", () => {
    if ($("dateInput")) $("dateInput").valueAsDate = new Date();

    document.addEventListener("click", async (e) => {
      const nav = e.target.closest(".nav-item[data-view]");
      if (nav) return switchView(nav.dataset.view);

      const fb = e.target.closest(".filter-pill[data-filter]");
      if (fb) {
        S.filter = fb.dataset.filter;
        document.querySelectorAll(".filter-pill").forEach((b) => b.classList.toggle("active", b === fb));
        return renderEpisodes();
      }

      const act = e.target.closest("[data-action]");
      if (!act) return;
      const a = act.dataset.action;

      if (a === "sync-all") { loadAll(true); toast("Dashboard synced!"); }
      else if (a === "focus-composer") { switchView("overview"); if ($("topicInput")) $("topicInput").focus(); }
      else if (a === "add-episode") addEpisode();
      else if (a === "use-starter") { if ($("topicInput")) { $("topicInput").value = act.dataset.prompt || ""; $("topicInput").focus(); } toast("Starter prompt loaded!"); }
      else if (a === "generate-ep") { await fetch("/api/episodes/" + act.dataset.id + "/generate", { method: "POST" }); toast("Render started!"); loadEpisodes(true); }
      else if (a === "gen-script") { await fetch("/api/episodes/" + act.dataset.id + "/script", { method: "POST" }); toast("Drafting script..."); loadEpisodes(true); }
      else if (a === "open-script") openScript(Number(act.dataset.id));
      else if (a === "close-script") $("scriptModal").classList.remove("open");
      else if (a === "save-script") saveScript();
      else if (a === "regen-scene") regenScene(Number(act.dataset.scene));
      else if (a === "dub-episode") dubEpisode();
      else if (a === "upload-youtube") uploadYouTube();
      else if (a === "delete-ep") { await fetch("/api/episodes/" + act.dataset.id, { method: "DELETE" }); toast("Episode deleted."); loadEpisodes(true); }
      else if (a === "watch-ep") openPlayer(Number(act.dataset.idx), act.dataset.mode || "full");
      else if (a === "switch-player-mode") openPlayer(S.playerIdx, act.dataset.mode);
      else if (a === "close-player") closePlayer();
      else if (a === "open-kit") openKit(Number(act.dataset.idx));
      else if (a === "close-kit") $("kitDrawer").classList.remove("open");
      else if (a === "copy-field") copyTxt($(act.dataset.target).value, act);
      else if (a === "copy-all-kit") copyTxt("TITLE:\n" + $("kitTitle").value + "\n\nDESCRIPTION:\n" + $("kitDesc").value + "\n\nTAGS:\n" + $("kitTags").value + "\n\nSHORTS:\n" + $("kitShorts").value, act);
      else if (a === "refresh-trends") { toast("Fetching fresh trends..."); await fetch("/api/trends/refresh", { method: "POST" }); await loadTrends(); toast("Trends updated!"); }
      else if (a === "queue-trend") { const t = S.trends[Number(act.dataset.idx)]; if (t) addEpisode(t.title); }
      else if (a === "apply-cast") {
        $("charBible").value = act.dataset.cast === "kids"
          ? "Aarav and Diya, two cheerful human Indian cartoon kids exploring everyday adventures together. Vibrant 2D Studio Ghibli and Pixar-style storybook scenery, warm sunlight, clean details, no text, no watermark."
          : "Pip, a cheerful little orange fox cub wearing a bright blue scarf, and his best friend Milo, a clever green turtle wearing red goggles. Vibrant 2D Studio Ghibli and Pixar-style storybook scenery, warm sunlight, clean details, no text, no watermark.";
        syncCast();
        saveSettings();
      }
      else if (a === "save-settings") saveSettings();
      else if (a === "save-stage-preview") saveStage(false);
      else if (a === "grid-stage-preview") saveStage(true);
      else if (a === "reset-stage-defaults") {
        await fetch("/api/studio-config/reset", { method: "POST" });
        await loadStudioCfg();
        await fetch("/api/stage-preview", { method: "POST" });
        refreshStageImg();
        toast("Stage reset to defaults!");
      }
    });

    on("topicInput", "keydown", (e) => { if (e.key === "Enter") addEpisode(); });
    on("globalSearch", "input", (e) => {
      S.search = e.target.value;
      if (S.search.trim() && S.view !== "episodes") switchView("episodes");
      renderEpisodes();
    });
    ["cfgScale", "cfgYOffset", "cfgXInset", "cfgWideZoom", "cfgSpeakerZoom"].forEach((id) => on(id, "input", syncLab));
    on("charBible", "input", syncCast);
    on("numScenes", "input", updateEstimators);
    on("runHour", "input", updateEstimators);
    on("playerModal", "click", (e) => { if (e.target === $("playerModal")) closePlayer(); });
    on("kitDrawer", "click", (e) => { if (e.target === $("kitDrawer")) $("kitDrawer").classList.remove("open"); });
    on("scriptModal", "click", (e) => { if (e.target === $("scriptModal")) $("scriptModal").classList.remove("open"); });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { closePlayer(); if ($("kitDrawer")) $("kitDrawer").classList.remove("open"); if ($("scriptModal")) $("scriptModal").classList.remove("open"); }
    });

    loadAll(true);
    setInterval(() => loadEpisodes(false), 4000);
  });
})();