/* choreo_sequencer_module.js — Module Chorégraphe 3D & Séquenceur Multi-Pistes
 * Fusionné dans LBG Virtual Avatar Studio CAS (.143:8090) :
 *  - Catalogue unifié des 225+ animations (VRMA, Mocap 3D, Danses SWG, IK 95 BPM)
 *  - Timeline multi-pistes interactive (Mouvements, Caméras, Expressions) + Playhead
 *  - Lecteur audio synchronisé (setMusicTime) + Analyseur FFT 16 bandes & Lip-Sync live
 *  - 10 Presets Caméras & Drones (incluant les 4 plans Aeysa) + Capture PNG & Enregistrement WebM
 */
(function () {
  "use strict";

  const PROCEDURAL_DANCES = {
    "Aeysa Viking Live (IK 95 BPM).pose": "aeysaSinging",
    "aeysaSinging": "aeysaSinging",
    "Cyber Groove Live.pose": "cyberGroove",
    "cyberGroove": "cyberGroove",
  };

  const CHOREO_CAM_PRESETS = {
    shot1_34:      { type: "fixed",  dist: 3.52, lookY: 0.84, height: 1.02, angle: 0.44,  fov: 28, name: "3/4 Plein Pied" },
    shot2_back:    { type: "fixed",  dist: 2.85, lookY: 0.94, height: 1.12, angle: 3.02,  fov: 30, name: "Vue de Dos Public" },
    shot3_profile: { type: "fixed",  dist: 2.12, lookY: 1.24, height: 1.28, angle: 1.24,  fov: 25, name: "Profil Micro" },
    shot4_front:   { type: "mobile", mode: "lerp", distStart: 2.58, distEnd: 2.38, lookYStart: 1.08, lookYEnd: 1.12, angleStart: 0.06, angleEnd: -0.04, fov: 26, name: "Face Caméra" },
    full:          { type: "fixed",  dist: 3.60, lookY: 0.88, height: 1.02, angle: 0.0,   fov: 27, name: "Silhouette Complète" },
    mid:           { type: "fixed",  dist: 2.55, lookY: 1.10, height: 1.16, angle: 0.0,   fov: 26, name: "Plan Américain" },
    bust:          { type: "fixed",  dist: 1.75, lookY: 1.32, height: 1.36, angle: 0.0,   fov: 24, name: "Buste Diva" },
    closeup:       { type: "fixed",  dist: 1.32, lookY: 1.42, height: 1.44, angle: 0.0,   fov: 23, name: "Gros Plan Visage" },
    drone_orbit:   { type: "mobile", mode: "orbit", dist: 3.40, lookY: 0.96, fov: 28, rotations: 1, name: "Orbite Drone 360°" },
    sway:          { type: "mobile", mode: "sway",  dist: 2.60, lookY: 1.12, amp: 0.35, fov: 26, name: "Balayage Scène" },
  };

  const EXP_PRESETS = {
    diva:     { name: "Diva Live",     aa: 0.78, oh: 0.36, ih: 0.22, relaxed: 0.28, happy: 0.06 },
    climax:   { name: "Climax Vocal",  aa: 1.00, oh: 0.48, ih: 0.32, relaxed: 0.36, happy: 0.04 },
    idol:     { name: "Idol Sourire",  aa: 0.65, oh: 0.20, ih: 0.42, relaxed: 0.20, happy: 0.22 },
    mystique: { name: "Mystique",      aa: 0.45, oh: 0.35, ih: 0.12, relaxed: 0.45, happy: 0.00 },
    neutral:  { name: "Neutre",        aa: 0.00, oh: 0.00, ih: 0.00, relaxed: 0.05, happy: 0.00 },
  };

  let mode = "cas"; // "cas" | "choreo"
  let manifest = { total: 0, categories: {} };
  let tracks = [];
  let sequence = {
    track_id: "aeysa_viking_95bpm",
    duration: 20.04,
    bpm: 95,
    motions: [],
    cameras: [],
    expressions: [],
  };

  let selectedCategory = "all";
  let currentMotionFile = "";
  let selectedBlock = null; // { type: "motions"|"cameras"|"expressions", index: number }
  let isPlaying = false;
  let curTime = 0.0;
  let rafId = null;
  let lastTickMs = 0;
  let audioEl = null;
  let audioCtx = null;
  let analyser = null;
  let freqData = null;
  let mediaRecorder = null;
  let recordedChunks = [];

  function bridge() {
    return window.LBGStudioBridge || {};
  }

  function toast(msg) {
    if (bridge().showToast) bridge().showToast(msg);
  }

  function fmtTime(sec) {
    const s = Math.max(0, Number(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m < 10 ? "0" : ""}${m}:${r < 10 ? "0" : ""}${r.toFixed(2)}`;
  }

  // =========================================================================
  // 1. CHANGEMENT DE MODE : AVATAR STUDIO (CAS) ↔ CHORÉGRAPHE & SÉQUENCEUR
  // =========================================================================
  function setStudioMode(nextMode) {
    mode = nextMode === "choreo" ? "choreo" : "cas";
    document.body.classList.toggle("mode-choreo", mode === "choreo");

    document.querySelectorAll(".mode-switch-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });

    const casSidebar = document.getElementById("cas-sidebar-panel");
    const choreoSidebar = document.getElementById("choreo-sidebar-panel");
    const timelineDrawer = document.getElementById("choreo-timeline-drawer");
    if (casSidebar) casSidebar.style.display = mode === "cas" ? "flex" : "none";
    if (choreoSidebar) choreoSidebar.style.display = mode === "choreo" ? "flex" : "none";
    if (timelineDrawer) timelineDrawer.style.display = mode === "choreo" ? "flex" : "none";

    // Mettre à jour le hash URL sans recharger la page
    const targetHash = mode === "choreo" ? "#choreo" : "#cas";
    if (window.location.hash !== targetHash) {
      history.replaceState(null, "", targetHash);
    }

    // Forcer le redimensionnement propre du canvas WebGL
    setTimeout(() => window.dispatchEvent(new Event("resize")), 40);

    if (mode === "choreo") {
      if (!manifest.total) initChoreoData();
      // Synchroniser le sélecteur de décor 3D
      const setSel = document.getElementById("set-select");
      const choreoSetSel = document.getElementById("choreo-stage-select");
      if (setSel && choreoSetSel) choreoSetSel.value = setSel.value;
    } else if (isPlaying) {
      pausePlayback();
    }
  }

  // =========================================================================
  // 2. CHARGEMENT CATALOGUE (225+ ANIMS), PISTES AUDIO & SÉQUENCE
  // =========================================================================
  async function initChoreoData() {
    try {
      const [mRes, tRes, sRes] = await Promise.all([
        fetch("/api/choreo/manifest?t=" + Date.now()),
        fetch("/api/choreo/tracks?t=" + Date.now()),
        fetch("/api/choreo/sequence?t=" + Date.now()),
      ]);
      if (mRes.ok) manifest = await mRes.json();
      if (tRes.ok) {
        const td = await tRes.json();
        tracks = td.tracks || [];
      }
      if (sRes.ok) {
        const sd = await sRes.json();
        if (sd && Array.isArray(sd.motions)) sequence = sd;
      }
    } catch (err) {
      console.warn("[Choreo] Erreur chargement données:", err);
    }

    renderCategoryPills();
    renderAnimCatalog();
    renderTrackSelector();
    renderCameraButtons();
    renderTimeline();
    updateTransportUI();
  }

  function renderCategoryPills() {
    const el = document.getElementById("choreo-cat-pills");
    if (!el) return;
    el.innerHTML = "";

    const makePill = (catKey, label) => {
      const btn = document.createElement("button");
      btn.className = "choreo-pill" + (selectedCategory === catKey ? " active" : "");
      btn.textContent = label;
      btn.onclick = () => {
        selectedCategory = catKey;
        renderCategoryPills();
        renderAnimCatalog();
      };
      el.appendChild(btn);
    };

    makePill("all", `Tout (${manifest.total || 0})`);
    Object.entries(manifest.categories || {}).forEach(([cat, items]) => {
      if (!Array.isArray(items) || !items.length) return;
      let shortName = cat;
      if (cat.includes("Mocap")) shortName = "🎬 Mocap";
      else if (cat.includes("Star Wars")) shortName = "🌌 SWG";
      else if (cat.includes("Danses")) shortName = "💃 Danses";
      else if (cat.includes("Capoeira")) shortName = "🥋 Capoeira";
      else if (cat.includes("Poses")) shortName = "✨ Poses";
      else if (cat.includes("Locomotion")) shortName = "🚶 Marches";
      else if (cat.length > 14) shortName = cat.slice(0, 13) + "…";
      makePill(cat, `${shortName} (${items.length})`);
    });
  }

  function renderAnimCatalog() {
    const list = document.getElementById("choreo-anim-list");
    if (!list) return;
    list.innerHTML = "";
    const q = (document.getElementById("choreo-search")?.value || "").trim().toLowerCase();

    const cats = selectedCategory === "all"
      ? (manifest.categories || {})
      : { [selectedCategory]: (manifest.categories || {})[selectedCategory] || [] };

    let count = 0;
    Object.entries(cats).forEach(([catName, files]) => {
      (files || []).forEach((file) => {
        const clean = file.replace(/\.(vrma|pose)$/i, "");
        if (q && !clean.toLowerCase().includes(q) && !catName.toLowerCase().includes(q)) return;
        count++;
        const isProc = Boolean(PROCEDURAL_DANCES[file]);
        const row = document.createElement("div");
        row.className = "choreo-anim-item" + (file === currentMotionFile ? " active" : "");
        row.innerHTML = `
          <div class="choreo-anim-name" title="${clean}">${isProc ? "🎤 " : ""}${clean}</div>
          <button class="choreo-add-btn" title="Ajouter ce mouvement à la timeline au curseur">+ TL</button>
        `;
        row.querySelector(".choreo-anim-name").onclick = () => {
          playMotion(file, true);
          renderAnimCatalog();
        };
        row.querySelector(".choreo-add-btn").onclick = (ev) => {
          ev.stopPropagation();
          addMotionBlock(file);
        };
        list.appendChild(row);
      });
    });

    if (!count) {
      list.innerHTML = `<div style="color:var(--text-muted);font-size:11px;padding:12px;text-align:center;">Aucune animation trouvée.</div>`;
    }
  }

  function renderTrackSelector() {
    const sel = document.getElementById("choreo-track-select");
    if (!sel) return;
    sel.innerHTML = "";
    tracks.forEach((tr) => {
      const opt = document.createElement("option");
      opt.value = tr.id;
      opt.textContent = tr.label;
      if (tr.id === sequence.track_id) opt.selected = true;
      sel.appendChild(opt);
    });
    if (tracks.length) loadTrackAudio(sel.value || tracks[0].id);
  }

  function renderCameraButtons() {
    const grid = document.getElementById("choreo-cam-grid");
    if (!grid) return;
    grid.innerHTML = "";
    Object.entries(CHOREO_CAM_PRESETS).forEach(([key, p]) => {
      const btn = document.createElement("button");
      btn.className = "btn-motion";
      btn.innerHTML = `<span>${p.type === "mobile" ? "🚁" : "🎥"}</span> ${p.name}`;
      btn.onclick = () => {
        applyCameraPreset(key, 0.5, true);
        toast(`Caméra : ${p.name}`);
      };
      grid.appendChild(btn);
    });
  }

  // =========================================================================
  // 3. MOTEUR DE LECTURE 3D (ANIMATION, CAMÉRA, AUDIO FFT, LIP-SYNC)
  // =========================================================================
  function playMotion(file, manualClick) {
    const vrm = bridge().getVrm && bridge().getVrm();
    if (!vrm) return;
    currentMotionFile = file;
    const hud = document.getElementById("choreo-hud-motion");
    if (hud) hud.textContent = file.replace(/\.(vrma|pose)$/i, "");

    const procKey = PROCEDURAL_DANCES[file];
    if (procKey) {
      if (vrm.stopVRMA) vrm.stopVRMA(0.22);
      if (vrm.setMusicTime) vrm.setMusicTime(isPlaying ? curTime : null);
      if (vrm.setPose) vrm.setPose(procKey, 0);
      if (vrm.setMicVisible) vrm.setMicVisible(true);
    } else {
      if (vrm.setPose) vrm.setPose("idle", 0);
      if (vrm.playVRMA) vrm.playVRMA(file, { loop: true });
      const speed = parseFloat(document.getElementById("choreo-speed-slider")?.value || "1.0");
      if (vrm.setSpeed) vrm.setSpeed(speed);
    }
    if (manualClick) toast(`Animation : ${file.replace(/\.(vrma|pose)$/i, "")}`);
  }

  function applyCameraPreset(presetKey, progress, immediate) {
    const vrm = bridge().getVrm && bridge().getVrm();
    if (!vrm || !vrm.setCamera) return;
    const p = CHOREO_CAM_PRESETS[presetKey] || CHOREO_CAM_PRESETS.full;
    if (bridge().stopAutoRotate) bridge().stopAutoRotate();

    if (p.type === "mobile") {
      const prog = Math.max(0, Math.min(1, progress || 0));
      const smooth = prog * prog * (3 - 2 * prog);
      if (p.mode === "lerp") {
        const dist = p.distStart + (p.distEnd - p.distStart) * smooth;
        const lookY = p.lookYStart + (p.lookYEnd - p.lookYStart) * smooth;
        const angle = (p.angleStart || 0) + ((p.angleEnd || 0) - (p.angleStart || 0)) * smooth;
        vrm.setCamera({ dist, lookY, height: lookY + 0.08, angle, fov: p.fov, immediate: true });
      } else if (p.mode === "orbit") {
        const angle = prog * Math.PI * 2 * (p.rotations || 1);
        vrm.setCamera({ dist: p.dist, lookY: p.lookY, height: p.lookY + 0.1, angle, fov: p.fov, immediate: true });
      } else if (p.mode === "sway") {
        const angle = Math.sin(prog * Math.PI * 2) * (p.amp || 0.35);
        vrm.setCamera({ dist: p.dist, lookY: p.lookY, height: p.lookY + 0.08, angle, fov: p.fov, immediate: true });
      }
    } else {
      vrm.setCamera({
        dist: p.dist,
        lookY: p.lookY,
        height: p.height || (p.lookY + 0.1),
        angle: p.angle || 0,
        fov: p.fov,
        immediate: Boolean(immediate),
      });
    }
  }

  function loadTrackAudio(trackId) {
    const tr = tracks.find((x) => x.id === trackId);
    if (!tr) return;
    sequence.track_id = tr.id;
    sequence.bpm = tr.bpm || 128;

    if (!audioEl) {
      audioEl = new Audio();
      audioEl.crossOrigin = "anonymous";
      audioEl.addEventListener("loadedmetadata", () => {
        if (Number.isFinite(audioEl.duration) && audioEl.duration > 1) {
          sequence.duration = Math.round(audioEl.duration * 100) / 100;
          renderTimeline();
          updateTransportUI();
        }
      });
      audioEl.addEventListener("ended", () => {
        pausePlayback();
        curTime = 0;
        updateTransportUI();
      });
    }
    if (audioEl.src !== new URL(tr.url, window.location.origin).href) {
      audioEl.src = tr.url;
      audioEl.load();
    }
    if (tr.duration) sequence.duration = tr.duration;
    renderTimeline();
    updateTransportUI();
  }

  function ensureAudioAnalyser() {
    if (!audioEl || audioCtx) return;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AC();
      const src = audioCtx.createMediaElementSource(audioEl);
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      freqData = new Uint8Array(analyser.frequencyBinCount);
      src.connect(analyser);
      analyser.connect(audioCtx.destination);
    } catch (e) {
      console.warn("[Choreo] WebAudio analyser indisponible:", e);
    }
  }

  function startPlayback() {
    if (isPlaying) return;
    isPlaying = true;
    lastTickMs = performance.now();
    const btn = document.getElementById("choreo-btn-play");
    if (btn) btn.innerHTML = "<span>⏸</span> Pause";

    if (audioEl && audioEl.src) {
      ensureAudioAnalyser();
      if (audioCtx && audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
      try {
        audioEl.currentTime = Math.min(curTime, Math.max(0, (audioEl.duration || sequence.duration) - 0.05));
        audioEl.play().catch(() => {});
      } catch (_) {}
    }

    currentMotionFile = ""; // forcer l'évaluation du bloc actif
    tickPlayback();
  }

  function pausePlayback() {
    isPlaying = false;
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    if (audioEl) {
      try { audioEl.pause(); } catch (_) {}
    }
    const vrm = bridge().getVrm && bridge().getVrm();
    if (vrm && vrm.setMusicTime) vrm.setMusicTime(null);
    if (vrm && vrm.setLiveSinging) vrm.setLiveSinging(false);
    const btn = document.getElementById("choreo-btn-play");
    if (btn) btn.innerHTML = "<span>▶</span> Play";
  }

  function stopPlayback() {
    pausePlayback();
    curTime = 0;
    if (audioEl) {
      try { audioEl.currentTime = 0; } catch (_) {}
    }
    updateTransportUI();
  }

  function evaluateAtTime(t, forceCamImmediate) {
    const vrm = bridge().getVrm && bridge().getVrm();
    if (!vrm) return;

    // 1. Synchroniser l'horloge musicale exacte (IK 95 BPM)
    if (vrm.setMusicTime && isPlaying) vrm.setMusicTime(t);

    // 2. Mouvement actif
    const actM = (sequence.motions || []).find((m) => t >= m.start && t < m.end);
    if (actM && actM.file !== currentMotionFile) {
      playMotion(actM.file, false);
    }

    // 3. Caméra active
    const actC = (sequence.cameras || []).find((c) => t >= c.start && t < c.end);
    if (actC) {
      const prog = (t - actC.start) / Math.max(0.1, actC.end - actC.start);
      applyCameraPreset(actC.preset, prog, forceCamImmediate);
    }

    // 4. FFT Audio + Lip-Sync & Expressions vocales
    let rms = 0.35;
    if (analyser && freqData && isPlaying) {
      analyser.getByteFrequencyData(freqData);
      let sum = 0;
      for (let i = 0; i < freqData.length; i++) sum += freqData[i];
      rms = Math.min(1.0, (sum / (freqData.length * 255)) * 2.1);
      drawMiniEq(freqData);
    }
    const actE = (sequence.expressions || []).find((e) => t >= e.start && t < e.end);
    if (actE && vrm.setLiveSinging) {
      const ep = EXP_PRESETS[actE.preset] || EXP_PRESETS.diva;
      if (actE.preset === "neutral") {
        vrm.setLiveSinging(false);
      } else {
        const energy = Math.min(1.0, Math.max(0.05, rms * 1.4));
        vrm.setLiveSinging(true, {
          aa: Math.min(1.0, ep.aa * energy * (0.75 + Math.max(0, Math.sin(t * 14)) * 0.3)),
          oh: ep.oh * energy,
          ih: ep.ih * energy,
          relaxed: ep.relaxed,
          happy: ep.happy,
          blink: ((t + 1.1) % 3.5) < 0.12 ? 0.9 : 0.0,
        });
      }
    }
  }

  function tickPlayback() {
    if (!isPlaying) return;
    const now = performance.now();
    const dt = (now - lastTickMs) / 1000;
    lastTickMs = now;

    if (audioEl && !audioEl.paused && Number.isFinite(audioEl.currentTime)) {
      curTime = audioEl.currentTime;
    } else {
      curTime += dt;
    }

    const maxDur = Math.max(5, Number(sequence.duration || 20));
    if (curTime >= maxDur) {
      curTime = 0;
      if (audioEl) {
        try { audioEl.currentTime = 0; } catch (_) {}
      }
    }

    evaluateAtTime(curTime, false);
    updateTransportUI();
    rafId = requestAnimationFrame(tickPlayback);
  }

  function drawMiniEq(bins) {
    const cvs = document.getElementById("choreo-mini-eq");
    if (!cvs) return;
    const ctx = cvs.getContext("2d");
    const W = cvs.width, H = cvs.height;
    ctx.clearRect(0, 0, W, H);
    const n = 16;
    const bw = (W - (n - 1) * 2) / n;
    for (let i = 0; i < n; i++) {
      const v = (bins[i] || 0) / 255;
      const h = Math.max(2, v * H);
      ctx.fillStyle = i < 8 ? "#00e5ff" : "#ff8c1a";
      ctx.fillRect(i * (bw + 2), H - h, bw, h);
    }
  }

  // =========================================================================
  // 4. TIMELINE MULTI-PISTES INTERACTIVE
  // =========================================================================
  function updateTransportUI() {
    const dur = Math.max(1, Number(sequence.duration || 20));
    const tc = document.getElementById("choreo-timecode");
    if (tc) tc.textContent = `${fmtTime(curTime)} / ${fmtTime(dur)}`;
    const ph = document.getElementById("choreo-playhead");
    if (ph) ph.style.left = `${Math.max(0, Math.min(100, (curTime / dur) * 100))}%`;
  }

  function renderTimeline() {
    const dur = Math.max(1, Number(sequence.duration || 20));
    const trackDefs = [
      { key: "motions",     elId: "tl-track-motions",     cls: "tl-blk-motion", labelFn: (b) => (b.file || "").replace(/\.(vrma|pose)$/i, "") },
      { key: "cameras",     elId: "tl-track-cameras",     cls: "tl-blk-cam",    labelFn: (b) => b.name || (CHOREO_CAM_PRESETS[b.preset]?.name || b.preset) },
      { key: "expressions", elId: "tl-track-expressions", cls: "tl-blk-exp",    labelFn: (b) => b.name || (EXP_PRESETS[b.preset]?.name || b.preset) },
    ];

    trackDefs.forEach(({ key, elId, cls, labelFn }) => {
      const lane = document.getElementById(elId);
      if (!lane) return;
      lane.innerHTML = "";
      (sequence[key] || []).forEach((blk, idx) => {
        const leftPct = Math.max(0, Math.min(100, (blk.start / dur) * 100));
        const widthPct = Math.max(1.5, Math.min(100 - leftPct, ((blk.end - blk.start) / dur) * 100));
        const div = document.createElement("div");
        const isSel = selectedBlock && selectedBlock.type === key && selectedBlock.index === idx;
        div.className = `tl-block ${cls}${isSel ? " selected" : ""}`;
        div.style.left = `${leftPct}%`;
        div.style.width = `${widthPct}%`;
        div.textContent = labelFn(blk);
        div.title = `${labelFn(blk)} (${fmtTime(blk.start)} → ${fmtTime(blk.end)})`;
        div.onclick = (ev) => {
          ev.stopPropagation();
          selectedBlock = { type: key, index: idx };
          curTime = blk.start;
          if (audioEl) { try { audioEl.currentTime = curTime; } catch (_) {} }
          evaluateAtTime(curTime, true);
          renderTimeline();
          updateTransportUI();
        };
        lane.appendChild(div);
      });
    });

    const delBtn = document.getElementById("choreo-btn-del-block");
    if (delBtn) delBtn.disabled = !selectedBlock;
  }

  function addMotionBlock(file) {
    const dur = Math.max(5, Number(sequence.duration || 20));
    const start = Math.round(curTime * 100) / 100;
    const end = Math.min(dur, Math.round((start + 4.0) * 100) / 100);
    sequence.motions = sequence.motions || [];
    sequence.motions.push({ start, end, file });
    sequence.motions.sort((a, b) => a.start - b.start);
    renderTimeline();
    toast(`+ Mouvement ajouté (${fmtTime(start)} → ${fmtTime(end)})`);
  }

  function addCameraBlock() {
    const sel = document.getElementById("choreo-add-cam-select");
    const preset = sel ? sel.value : "shot1_34";
    const dur = Math.max(5, Number(sequence.duration || 20));
    const start = Math.round(curTime * 100) / 100;
    const end = Math.min(dur, Math.round((start + 3.5) * 100) / 100);
    sequence.cameras = sequence.cameras || [];
    sequence.cameras.push({ start, end, preset, name: CHOREO_CAM_PRESETS[preset]?.name || preset });
    sequence.cameras.sort((a, b) => a.start - b.start);
    renderTimeline();
    toast(`+ Caméra ajoutée : ${CHOREO_CAM_PRESETS[preset]?.name || preset}`);
  }

  function addExpBlock() {
    const sel = document.getElementById("choreo-add-exp-select");
    const preset = sel ? sel.value : "diva";
    const dur = Math.max(5, Number(sequence.duration || 20));
    const start = Math.round(curTime * 100) / 100;
    const end = Math.min(dur, Math.round((start + 4.0) * 100) / 100);
    sequence.expressions = sequence.expressions || [];
    sequence.expressions.push({ start, end, preset, name: EXP_PRESETS[preset]?.name || preset });
    sequence.expressions.sort((a, b) => a.start - b.start);
    renderTimeline();
    toast(`+ Expression ajoutée : ${EXP_PRESETS[preset]?.name || preset}`);
  }

  function deleteSelectedBlock() {
    if (!selectedBlock) return;
    const arr = sequence[selectedBlock.type];
    if (Array.isArray(arr) && selectedBlock.index >= 0 && selectedBlock.index < arr.length) {
      arr.splice(selectedBlock.index, 1);
      selectedBlock = null;
      renderTimeline();
      toast("Bloc supprimé de la timeline");
    }
  }

  async function saveSequence() {
    try {
      const res = await fetch("/api/choreo/sequence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(sequence),
      });
      if (res.ok) toast("💾 Séquence sauvegardée sur .143 !");
      else toast("❌ Erreur sauvegarde séquence");
    } catch (_) {
      toast("❌ Erreur réseau sauvegarde");
    }
  }

  function loadAeysaVikingPreset() {
    sequence = {
      track_id: "aeysa_viking_95bpm",
      duration: 20.04,
      bpm: 95,
      motions: [{ start: 0.0, end: 20.04, file: "Aeysa Viking Live (IK 95 BPM).pose" }],
      cameras: [
        { start: 0.0,   end: 5.60,  preset: "shot1_34",      name: "3/4 Plein Pied" },
        { start: 5.60,  end: 8.00,  preset: "shot2_back",    name: "Vue de Dos Public" },
        { start: 8.00,  end: 13.77, preset: "shot3_profile", name: "Profil Micro" },
        { start: 13.77, end: 20.04, preset: "shot4_front",   name: "Face Caméra" },
      ],
      expressions: [
        { start: 0.0,  end: 8.00,  preset: "diva",   name: "Diva Live" },
        { start: 8.00, end: 20.04, preset: "climax", name: "Climax Vocal" },
      ],
    };
    const trSel = document.getElementById("choreo-track-select");
    if (trSel) trSel.value = "aeysa_viking_95bpm";
    loadTrackAudio("aeysa_viking_95bpm");
    if (bridge().setStage) bridge().setStage("cyber_viking");
    const stSel = document.getElementById("choreo-stage-select");
    if (stSel) stSel.value = "cyber_viking";
    curTime = 0;
    renderTimeline();
    evaluateAtTime(0, true);
    toast("⚔️ Preset Aeysa Cyber-Nordic Viking (4 plans · 95 BPM) chargé !");
  }

  function captureFramePng() {
    const cvs = document.querySelector("#avatar-host canvas");
    if (!cvs) { toast("Canvas 3D introuvable"); return; }
    const a = document.createElement("a");
    a.href = cvs.toDataURL("image/png");
    a.download = `lbg_studio_frame_${Date.now()}.png`;
    a.click();
    toast("📸 Frame PNG capturée !");
  }

  function toggleWebmRecording() {
    const btn = document.getElementById("choreo-btn-rec");
    if (mediaRecorder && mediaRecorder.state === "recording") {
      mediaRecorder.stop();
      if (btn) btn.innerHTML = "<span>🔴</span> Enregistrer WebM";
      return;
    }
    const cvs = document.querySelector("#avatar-host canvas");
    if (!cvs || !cvs.captureStream) { toast("Capture vidéo non supportée"); return; }
    recordedChunks = [];
    const stream = cvs.captureStream(30);
    mediaRecorder = new MediaRecorder(stream, { mimeType: "video/webm;codecs=vp9" });
    mediaRecorder.ondataavailable = (e) => { if (e.data.size > 0) recordedChunks.push(e.data); };
    mediaRecorder.onstop = () => {
      const blob = new Blob(recordedChunks, { type: "video/webm" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `lbg_choreo_${Date.now()}.webm`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      toast("🎬 Vidéo WebM téléchargée !");
    };
    mediaRecorder.start();
    if (btn) btn.innerHTML = "<span>⏹</span> Stop Enregistrement";
    toast("🔴 Enregistrement WebM démarré...");
  }

  // =========================================================================
  // 5. BRANCHEMENT DOM AU CHARGEMENT
  // =========================================================================
  function bindEvents() {
    document.querySelectorAll(".mode-switch-btn").forEach((btn) => {
      btn.addEventListener("click", () => setStudioMode(btn.dataset.mode));
    });

    // Sous-onglets de la sidebar Chorégraphe
    document.querySelectorAll(".choreo-subtab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".choreo-subtab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".choreo-subtab-content").forEach((c) => c.classList.remove("active"));
        btn.classList.add("active");
        const target = document.getElementById(btn.dataset.subtab);
        if (target) target.classList.add("active");
      });
    });

    document.getElementById("choreo-search")?.addEventListener("input", renderAnimCatalog);
    document.getElementById("choreo-track-select")?.addEventListener("change", (e) => loadTrackAudio(e.target.value));
    document.getElementById("choreo-stage-select")?.addEventListener("change", (e) => {
      if (bridge().setStage) bridge().setStage(e.target.value);
      const casSel = document.getElementById("set-select");
      if (casSel) casSel.value = e.target.value;
    });
    document.getElementById("choreo-speed-slider")?.addEventListener("input", (e) => {
      const sp = parseFloat(e.target.value);
      const val = document.getElementById("choreo-speed-val");
      if (val) val.textContent = `${sp.toFixed(2)}×`;
      const vrm = bridge().getVrm && bridge().getVrm();
      if (vrm && vrm.setSpeed) vrm.setSpeed(sp);
    });
    document.getElementById("choreo-mic-toggle")?.addEventListener("change", (e) => {
      const vrm = bridge().getVrm && bridge().getVrm();
      if (vrm && vrm.setMicVisible) vrm.setMicVisible(e.target.checked);
    });

    document.getElementById("choreo-btn-play")?.addEventListener("click", () => {
      if (isPlaying) pausePlayback();
      else startPlayback();
    });
    document.getElementById("choreo-btn-stop")?.addEventListener("click", stopPlayback);
    document.getElementById("choreo-btn-add-cam")?.addEventListener("click", addCameraBlock);
    document.getElementById("choreo-btn-add-exp")?.addEventListener("click", addExpBlock);
    document.getElementById("choreo-btn-del-block")?.addEventListener("click", deleteSelectedBlock);
    document.getElementById("choreo-btn-save")?.addEventListener("click", saveSequence);
    document.getElementById("choreo-btn-preset-aeysa")?.addEventListener("click", loadAeysaVikingPreset);
    document.getElementById("choreo-btn-snap")?.addEventListener("click", captureFramePng);
    document.getElementById("choreo-btn-rec")?.addEventListener("click", toggleWebmRecording);

    // Scrubbing au clic sur la zone des pistes de la timeline
    const tracksArea = document.getElementById("choreo-tracks-scroll");
    if (tracksArea) {
      tracksArea.addEventListener("click", (ev) => {
        const rect = tracksArea.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
        curTime = ratio * Math.max(1, Number(sequence.duration || 20));
        if (audioEl) { try { audioEl.currentTime = curTime; } catch (_) {} }
        evaluateAtTime(curTime, true);
        updateTransportUI();
      });
    }

    // Détection automatique de #choreo ou ?mode=choreo au démarrage (redirection depuis .140/choreographer.html)
    const params = new URLSearchParams(window.location.search);
    if (window.location.hash.includes("choreo") || params.get("mode") === "choreo") {
      setStudioMode("choreo");
    }
  }

  window.addEventListener("DOMContentLoaded", bindEvents);
  window.LBGChoreoModule = { setStudioMode, loadAeysaVikingPreset, initChoreoData };
})();
