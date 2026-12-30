/* NestCast Studio Frontend Controller — Hardware-Driven Auto Acoustic Engine */

const I18N = {
  de: {
    subtitle: "Windows-Audio an Google Nest & Echo · Auto Acoustic Engine",
    ready: "Bereit",
    live: "LIVE",
    preview: "AUDIO-TEST",
    monitorEyebrow: "LIVE AUDIO-MONITOR",
    silence: "STILLE",
    signalActive: "SIGNAL AKTIV",
    previewStart: "Pegel testen",
    previewStop: "Test stoppen",
    startStreaming: "Streaming starten",
    stopStreaming: "Streaming stoppen",
    connecting: "Verbinde...",
    metricFormat: "FORMAT",
    metricBitrate: "DATENRATE",
    metricClients: "CLIENTS",
    metricTime: "LAUFZEIT",
    speakersTitle: "Lautsprecher & Acoustic Engine",
    rescan: "Neu suchen",
    add: "Hinzufügen",
    searchingTitle: "Suche nach Google Nest & Chromecast im WLAN...",
    searchingSub: "Stelle sicher, dass PC und Lautsprecher im selben Netzwerk sind oder füge eine IP manuell hinzu.",
    sourceTitle: "Audioquelle (Windows)",
    captureDeviceLabel: "Aufnahmegerät (WASAPI Loopback)",
    sourceHint: "WASAPI-Loopback greift den gesamten PC-Ton direkt und ohne virtuelle Treiber ab.",
    gainLabel: "Verstärkung (Software-Gain)",
    qualityTitle: "Stream-Modus & Latenz",
    ultraLowTag: "~0,15 s Latenz · Empfohlen",
    groupsTag: "Gruppen",
    compatTag: "Universell",
    udpDesc: "Natives Google Cast Mirroring (UDP/RTP) · Sofortige Reaktion · Keine Firewall-Regel nötig",
    wavDesc: "Unkomprimiert 48 kHz · Für Lautsprechergruppen (~3–8 s Puffer)",
    mp3Desc: "Geringe WLAN-Last · Fallback für ältere Cast-Geräte",
    targetDelayLabel: "Ziel-Latenz (Empfänger-Puffer)",
    opusBitrateLabel: "Opus-Qualität",
    bitrateLabel: "MP3-Bitrate",
    activityTitle: "Netzwerk & Protokoll",
    fwTitle: "Firewall-Hinweis",
    fwDesc: "Falls dein Nest-Lautsprecher stumm bleibt, gib den Streaming-Port im privaten WLAN frei.",
    fwButton: "Port freigeben",
    settingsTitle: "Einstellungen",
    networkAdapterLabel: "Netzwerk-Schnittstelle (LAN-IP)",
    networkAdapterHint: "„Automatisch“ ermittelt per Windows-Routingtabelle exakt die LAN-IP zum jeweiligen Nest-Lautsprecher (auch mit VPN/WSL).",
    portLabel: "Streaming-Port (TCP)",
    portHint: "Änderung nach Neustart aktiv.",
    prerollLabel: "Pre-Roll Puffer",
    prerollHint: "Initialer Datenstoß für schnelleres Anlaufen (nur HTTP-Modus).",
    minimizeTrayLabel: "Beim Schließen während des Streamings in die Taskleiste minimieren",
    autoCompensateLabel: "Loopback-Pegelkompensation bei Windows-Sync (verhindert doppeltes Leiserwerden)",
    masterLabel: "MASTER",
    winSyncBtn: "Windows-Sync",
    calBtn: "Kalibrieren",
    engineActive: "Auto-DSP Aktiv",
    engineBypass: "Bypass (Roh)",
    privacyTitle: "100 % Lokal & Sicher",
    privacyDesc: "Keine Cloud, keine Lizenz-Server, keine Telemetrie, keine Kernel-Treiber. Die Steueroberfläche akzeptiert ausschließlich Verbindungen von localhost (127.0.0.1).",
    cancel: "Abbrechen",
    save: "Speichern",
    selectSpeakerFirst: "Bitte wähle zuerst mindestens einen Lautsprecher aus.",
    settingsSaved: "Einstellungen gespeichert.",
    groupLoopback: "System-Audio (WASAPI Loopback · Treiberfrei)",
    groupInput: "Eingabegeräte (Mikrofon / Virtuelles Kabel)",
    autoIp: "Automatisch (empfohlen)",
    stateLive: "LIVE",
    stateBuffering: "PUFFERT",
    stateReady: "BEREIT",
    stateOffline: "OFFLINE",
    fwOpen: "Firewall OK",
    fwClosed: "Firewall prüfen",
  },
  en: {
    subtitle: "Windows System Audio to Google Nest & Echo · Auto Acoustic Engine",
    ready: "Ready",
    live: "LIVE",
    preview: "MONITORING",
    monitorEyebrow: "LIVE AUDIO MONITOR",
    silence: "SILENCE",
    signalActive: "SIGNAL ACTIVE",
    previewStart: "Test Levels",
    previewStop: "Stop Test",
    startStreaming: "Start Streaming",
    stopStreaming: "Stop Streaming",
    connecting: "Connecting...",
    metricFormat: "FORMAT",
    metricBitrate: "BITRATE",
    metricClients: "CLIENTS",
    metricTime: "UPTIME",
    speakersTitle: "Speakers & Acoustic Engine",
    rescan: "Rescan",
    add: "Add",
    searchingTitle: "Scanning Wi-Fi for Google Nest & Chromecast...",
    searchingSub: "Make sure your PC and speakers are on the same network, or add an IP manually.",
    sourceTitle: "Audio Source (Windows)",
    captureDeviceLabel: "Capture Device (WASAPI Loopback)",
    sourceHint: "WASAPI Loopback captures all PC audio directly with zero virtual drivers.",
    gainLabel: "Software Gain Boost",
    qualityTitle: "Stream Mode & Latency",
    ultraLowTag: "~0.15s Lag · Recommended",
    groupsTag: "Groups",
    compatTag: "Universal",
    udpDesc: "Native Google Cast Mirroring (UDP/RTP) · Instant response · No firewall rule required",
    wavDesc: "Uncompressed 48 kHz · For speaker groups (~3–8s buffer)",
    mp3Desc: "Low Wi-Fi bandwidth · Fallback for older Cast hardware",
    targetDelayLabel: "Target Latency (Receiver Buffer)",
    opusBitrateLabel: "Opus Quality",
    bitrateLabel: "MP3 Bitrate",
    activityTitle: "Network & Activity Log",
    fwTitle: "Firewall Notice",
    fwDesc: "If your Nest speaker stays silent, allow the local streaming port on Private networks.",
    fwButton: "Allow Port",
    settingsTitle: "Settings",
    networkAdapterLabel: "Network Interface (LAN IP)",
    networkAdapterHint: "Auto picks the exact local IP routing to each Cast speaker (works reliably with VPN/WSL).",
    portLabel: "Streaming Port (TCP)",
    portHint: "Requires restart to take effect.",
    prerollLabel: "Pre-Roll Buffer",
    prerollHint: "Initial burst sent on connect for faster playback start (HTTP mode only).",
    minimizeTrayLabel: "Minimize to system tray when closing while streaming",
    autoCompensateLabel: "Loopback level compensation with Windows sync (prevents double attenuation)",
    masterLabel: "MASTER",
    winSyncBtn: "Windows Sync",
    calBtn: "Calibrate",
    engineActive: "Auto-DSP Active",
    engineBypass: "Bypass (Raw)",
    privacyTitle: "100% Local & Private",
    privacyDesc: "No cloud, no license servers, no telemetry, no kernel drivers. The control UI only accepts localhost (127.0.0.1).",
    cancel: "Cancel",
    save: "Save",
    selectSpeakerFirst: "Please select at least one speaker first.",
    settingsSaved: "Settings saved.",
    groupLoopback: "System Audio (WASAPI Loopback · Driver-Free)",
    groupInput: "Input Devices (Mic / Virtual Cable)",
    autoIp: "Automatic (Recommended)",
    stateLive: "LIVE",
    stateBuffering: "BUFFERING",
    stateReady: "READY",
    stateOffline: "OFFLINE",
    fwOpen: "Firewall OK",
    fwClosed: "Check Firewall",
  },
};

const state = {
  lang: "de",
  settings: {},
  streaming: false,
  preview: false,
  busy: false,
  speakers: [],
  selectedSpeakerIds: new Set(),
  testingSpeakerId: null,
  engine: {
    enabled: true,
    speaker_count: 0,
    total_piston_cm2: 0,
    equiv_woofer_mm: 0,
    master_volume_pct: 75,
    loudness_bass_db: 0,
    coupling_db: 0,
    limiter_ceiling_dbfs: -1.6,
    has_calibrated: false,
    models: [],
  },
  masterVolume: 0.75,
  masterMuted: false,
  linkWindowsVolume: false,
  winVolume: { available: true, volume: 1.0, muted: false },
  audioDevices: [],
  networkInterfaces: [],
  firewall: { exists: false, port: 8787 },
  metrics: {
    running: false,
    is_silence: true,
    level_left: 0,
    level_right: 0,
    peak_left: 0,
    peak_right: 0,
    spectrum: new Array(24).fill(0),
    bitrate_kbps: 0,
    elapsed_seconds: 0,
    client_count: 0,
    engine_live: { active: false, limiter_gr_db: 0, vb_activity: 0, loudness_db: 0, coupling_db: 0 },
  },
};

const $ = (id) => document.getElementById(id);

function t(key) {
  return (I18N[state.lang] && I18N[state.lang][key]) || I18N.de[key] || key;
}

function applyTranslations() {
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key) el.textContent = t(key);
  });
  $("langLabel").textContent = state.lang.toUpperCase();
  updateStatusUI();
  updateFirewallUI();
  renderAudioDevices();
  renderAcousticEngine();
  renderSpeakers();
}

let toastTimer = null;
function showToast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3400);
}

async function api(method, url, body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function formatDuration(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(rem)}` : `${pad(m)}:${pad(rem)}`;
}

// ---------- UI Rendering ----------

function updateStatusUI() {
  const pill = $("globalStatusPill");
  const statusText = $("globalStatusText");
  const brandIcon = $("brandIcon");
  const ctaBtn = $("streamToggleBtn");
  const ctaText = $("ctaText");
  const ctaIcon = $("ctaIcon");
  const previewBtn = $("previewBtn");
  const previewLabel = $("previewBtnLabel");

  pill.classList.remove("live", "preview");
  brandIcon.classList.toggle("live", state.streaming);
  ctaBtn.classList.toggle("live", state.streaming);
  ctaBtn.disabled = state.busy;

  if (state.streaming) {
    pill.classList.add("live");
    statusText.textContent = `${t("live")} · ${formatDuration(state.metrics.elapsed_seconds)}`;
    ctaText.textContent = t("stopStreaming");
    ctaIcon.innerHTML = `<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><rect x="5" y="5" width="14" height="14" rx="2.5"/></svg>`;
  } else if (state.preview) {
    pill.classList.add("preview");
    statusText.textContent = t("preview");
    ctaText.textContent = state.busy ? t("connecting") : t("startStreaming");
    ctaIcon.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>`;
  } else {
    statusText.textContent = t("ready");
    ctaText.textContent = state.busy ? t("connecting") : t("startStreaming");
    ctaIcon.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>`;
  }

  previewBtn.classList.toggle("active", state.preview);
  previewBtn.disabled = state.streaming;
  previewLabel.textContent = state.preview ? t("previewStop") : t("previewStart");

  const fmt = state.settings.stream_format || "cast_udp";
  const br = state.settings.mp3_bitrate || 320;
  const delay = state.settings.target_delay_ms ?? 120;
  if (fmt === "cast_udp") {
    $("metricFormat").textContent = `OPUS · ${delay} ms`;
  } else if (fmt === "mp3") {
    $("metricFormat").textContent = `MP3 · ${br}k`;
  } else {
    $("metricFormat").textContent = "WAV · 48 kHz";
  }
  if (typeof scheduleVisualizer === "function") {
    scheduleVisualizer();
  }
}

function updateFirewallUI() {
  const badgeBtn = $("firewallBadgeBtn");
  const badgeLbl = $("firewallBadgeLabel");
  const banner = $("firewallBanner");
  const ok = Boolean(state.firewall && state.firewall.exists);
  const needsHttpPort = (state.settings.stream_format || "cast_udp") !== "cast_udp";
  badgeBtn.classList.toggle("fw-ok", ok || !needsHttpPort);
  badgeBtn.classList.toggle("fw-warn", !ok && needsHttpPort);
  badgeLbl.textContent = ok || !needsHttpPort ? t("fwOpen") : t("fwClosed");
  banner.classList.toggle("hidden", ok || !needsHttpPort);
}

function updateMasterUI() {
  const pct = Math.round((state.masterVolume ?? 0.75) * 100);
  const slider = $("masterVolSlider");
  if (document.activeElement !== slider) {
    slider.value = pct;
  }
  $("masterVolValue").textContent = `${pct}%`;

  const muteBtn = $("masterMuteBtn");
  muteBtn.classList.toggle("muted", Boolean(state.masterMuted));
  muteBtn.innerHTML = state.masterMuted
    ? `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>`
    : `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>`;

  const linkBtn = $("winLinkBtn");
  linkBtn.classList.toggle("linked", Boolean(state.linkWindowsVolume));
  if (state.winVolume && state.winVolume.available === false) {
    linkBtn.disabled = true;
  }
}

function renderAcousticEngine() {
  const bar = $("acousticEngineBar");
  const toggleBtn = $("engineToggleBtn");
  const toggleLbl = $("engineToggleLabel");
  const eng = state.engine || {};
  const enabled = eng.enabled !== false;

  bar.classList.toggle("bypass", !enabled);
  toggleBtn.classList.toggle("active", enabled);
  toggleLbl.textContent = enabled ? t("engineActive") : t("engineBypass");

  // Compute live summary from currently selected speakers so UI reacts immediately
  const selected = state.speakers.filter((s) => state.selectedSpeakerIds.has(s.id));
  const scope = selected.length ? selected : state.speakers.filter((s) => s.online);

  if (scope.length) {
    const modelMap = new Map();
    let area = 0;
    scope.forEach((sp) => {
      const hw = sp.hardware || {};
      const key = hw.display_model || sp.model || "Speaker";
      modelMap.set(key, (modelMap.get(key) || 0) + 1);
      area += Number(hw.piston_area_cm2 || 8.4);
    });
    const parts = Array.from(modelMap.entries()).map(([m, c]) => (c > 1 ? `${c}× ${m}` : m));
    $("engineSummaryText").textContent = parts.join(" + ");

    const eqMm = Math.round((20 * Math.sqrt(area / Math.PI)) / 0.82);
    $("chipPiston").textContent = `${area.toFixed(0)} cm² (≈ ${eqMm} mm Treiber)`;

    const n = scope.length;
    const coupDb = n <= 1 ? 0 : -Math.min(3.5, 1.15 * Math.log2(n));
    $("chipCoupling").textContent = `Coupling: ${coupDb.toFixed(1)} dB (${n}×)`;
  } else {
    $("engineSummaryText").textContent = "Warte auf Lautsprecher...";
    $("chipPiston").textContent = "Membranfläche: –";
    $("chipCoupling").textContent = "Coupling: 0.0 dB";
  }

  const loudDb = Number(eng.loudness_bass_db ?? 0);
  const volPct = Math.round((state.masterVolume ?? 0.75) * 100);
  $("chipLoudness").textContent = `ISO-226: +${loudDb.toFixed(1)} dB @ ${volPct}%`;
  $("chipLoudness").classList.toggle("hot", enabled && loudDb >= 0.5);

  const ceilDb = Number(eng.limiter_ceiling_dbfs ?? -1.6);
  const live = (state.metrics && state.metrics.engine_live) || {};
  const grDb = Number(live.limiter_gr_db ?? 0);
  const limText = `Anti-Limiter ${ceilDb.toFixed(1)} dBFS · GR ${grDb.toFixed(1)} dB`;
  if ($("chipLimiter").textContent !== limText) $("chipLimiter").textContent = limText;
  $("chipLimiter").classList.toggle("warn", enabled && grDb <= -0.5);

  const vbAct = Number(live.vb_activity ?? 0);
  const atsrText = vbAct > 0.05 && enabled ? "ATSR Virtual Bass ●" : "ATSR Virtual Bass";
  if ($("chipAtsr").textContent !== atsrText) $("chipAtsr").textContent = atsrText;
  $("chipAtsr").classList.toggle("hot", enabled && vbAct > 0.05);
}

let _lastLimText = "";
let _lastLimWarn = null;
let _lastAtsrText = "";
let _lastAtsrHot = null;

function updateEngineLiveChips() {
  const eng = state.engine || {};
  const enabled = eng.enabled !== false;
  const ceilDb = Number(eng.limiter_ceiling_dbfs ?? -1.6);
  const live = (state.metrics && state.metrics.engine_live) || {};
  const grDb = Number(live.limiter_gr_db ?? 0);
  const limText = `Anti-Limiter ${ceilDb.toFixed(1)} dBFS · GR ${grDb.toFixed(1)} dB`;
  const limWarn = enabled && grDb <= -0.5;
  if (limText !== _lastLimText) {
    $("chipLimiter").textContent = limText;
    _lastLimText = limText;
  }
  if (limWarn !== _lastLimWarn) {
    $("chipLimiter").classList.toggle("warn", limWarn);
    _lastLimWarn = limWarn;
  }
  const vbAct = Number(live.vb_activity ?? 0);
  const atsrHot = enabled && vbAct > 0.05;
  const atsrText = atsrHot ? "ATSR Virtual Bass ●" : "ATSR Virtual Bass";
  if (atsrText !== _lastAtsrText) {
    $("chipAtsr").textContent = atsrText;
    _lastAtsrText = atsrText;
  }
  if (atsrHot !== _lastAtsrHot) {
    $("chipAtsr").classList.toggle("hot", atsrHot);
    _lastAtsrHot = atsrHot;
  }
}

function updateFormatUI() {
  const fmt = state.settings.stream_format || "cast_udp";
  const br = Number(state.settings.mp3_bitrate || 320);
  const opusBr = Number(state.settings.opus_bitrate || 256000);
  const delay = Number(state.settings.target_delay_ms ?? 120);

  $("fmtUdpBtn").classList.toggle("active", fmt === "cast_udp");
  $("fmtWavBtn").classList.toggle("active", fmt === "wav");
  $("fmtMp3Btn").classList.toggle("active", fmt === "mp3");
  $("udpOptionsRow").classList.toggle("hidden", fmt !== "cast_udp");
  $("mp3BitrateRow").classList.toggle("hidden", fmt !== "mp3");

  $("targetDelaySlider").value = delay;
  $("targetDelayVal").textContent = `${delay} ms`;

  document.querySelectorAll("#bitrateGroup .pill-opt").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.br) === br);
  });
  document.querySelectorAll("#opusBitrateGroup .pill-opt").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.opus) === opusBr);
  });
  updateStatusUI();
  updateFirewallUI();
}

function renderAudioDevices() {
  const sel = $("audioDeviceSelect");
  const currentId = state.settings.audio_device_id;
  const currentName = String(state.settings.audio_device_name || "").trim().toLowerCase();
  sel.innerHTML = "";

  const loopbacks = state.audioDevices.filter((d) => d.kind === "loopback");
  const inputs = state.audioDevices.filter((d) => d.kind !== "loopback");

  const hasNameMatch = currentName
    ? state.audioDevices.some(
        (d) =>
          String(d.raw_name || "").trim().toLowerCase() === currentName ||
          String(d.name || "").trim().toLowerCase() === currentName
      )
    : false;

  const makeGroup = (label, list) => {
    if (!list.length) return;
    const og = document.createElement("optgroup");
    og.label = label;
    list.forEach((d) => {
      const opt = document.createElement("option");
      opt.value = String(d.id);
      opt.dataset.rawName = d.raw_name || d.name || "";
      const star = d.is_default ? "★ " : "";
      opt.textContent = `${star}${d.name} (${Math.round(d.sample_rate / 1000)} kHz · ${d.channels}ch)`;
      if (hasNameMatch) {
        const rn = String(d.raw_name || "").trim().toLowerCase();
        const nm = String(d.name || "").trim().toLowerCase();
        if (rn === currentName || nm === currentName) {
          opt.selected = true;
        }
      } else if (currentId !== null && currentId !== undefined && Number(currentId) === d.id) {
        opt.selected = true;
      } else if ((currentId === null || currentId === undefined) && d.is_default) {
        opt.selected = true;
      }
      og.appendChild(opt);
    });
    sel.appendChild(og);
  };

  makeGroup(t("groupLoopback"), loopbacks);
  makeGroup(t("groupInput"), inputs);
}

function getSelectedAudioDevice() {
  const sel = $("audioDeviceSelect");
  const devVal = sel.value;
  const opt = sel.options[sel.selectedIndex];
  return {
    deviceId: devVal !== "" ? Number(devVal) : null,
    deviceName: opt ? (opt.dataset.rawName || "") : "",
  };
}

function speakerIconSvg(castType) {
  if (castType === "bluetooth") {
    return `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9"><polyline points="6.5 6.5 17.5 17.5 12 23 12 1 17.5 6.5 6.5 17.5"/></svg>`;
  }
  if (castType === "group") {
    return `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9"><rect x="2" y="5" width="8" height="14" rx="2"/><circle cx="6" cy="14" r="2"/><rect x="14" y="5" width="8" height="14" rx="2"/><circle cx="18" cy="14" r="2"/></svg>`;
  }
  if (castType === "cast") {
    return `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9"><rect x="2" y="4" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="18" x2="12" y2="21"/></svg>`;
  }
  return `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9"><rect x="5" y="2" width="14" height="20" rx="4"/><circle cx="12" cy="14" r="3.5"/><circle cx="12" cy="7" r="1" fill="currentColor"/></svg>`;
}

const volumeTimers = new Map();

function renderSpeakers() {
  if (document.activeElement && document.activeElement.closest("#speakerList")) {
    renderAcousticEngine();
    return;
  }

  const list = $("speakerList");
  const empty = $("speakerEmptyState");
  $("speakerCount").textContent = String(state.speakers.length);

  if (!state.speakers.length) {
    list.innerHTML = "";
    list.appendChild(empty);
    empty.classList.remove("hidden");
    renderAcousticEngine();
    return;
  }

  if (state.selectedSpeakerIds.size === 0) {
    const saved = state.settings.last_selected_speakers || [];
    saved.forEach((sid) => {
      if (state.speakers.some((s) => s.id === sid)) state.selectedSpeakerIds.add(sid);
    });
    if (state.selectedSpeakerIds.size === 0) {
      state.speakers.filter((s) => s.online).forEach((s) => state.selectedSpeakerIds.add(s.id));
    }
  }

  list.innerHTML = "";

  state.speakers.forEach((sp) => {
    const selected = state.selectedSpeakerIds.has(sp.id);
    const hw = sp.hardware || {};
    const cal = sp.calibration || {};

    const card = document.createElement("div");
    card.className = `speaker-card${selected ? " selected" : ""}${sp.casting ? " casting" : ""}${state.testingSpeakerId === sp.id ? " testing" : ""}`;

    let tagClass = "ready";
    let tagText = t("stateReady");
    if (!sp.online) {
      tagClass = "offline";
      tagText = t("stateOffline");
    } else if (sp.casting && sp.player_state === "BUFFERING") {
      tagClass = "buffering";
      tagText = t("stateBuffering");
    } else if (sp.casting) {
      tagClass = "live";
      tagText = t("stateLive");
    }

    const volPct = Math.round((sp.volume ?? 0.5) * 100);
    const removeBtnHtml = sp.is_manual
      ? `<button type="button" class="icon-btn-sm remove-manual-btn" title="Entfernen">✕</button>`
      : "";

    const effDelay = Number(cal.effective_delay_ms ?? cal.delay_ms ?? 0);
    const syncControlHtml = `
      <span class="sync-stepper mono" title="Sync-Verzögerung live anpassen (0–900 ms)">
        <button type="button" class="sync-step-btn" data-delta="-10" title="-10 ms">−</button>
        <input type="number" class="sync-ms-input mono" min="0" max="900" step="5" value="${effDelay}" />
        <span class="sync-ms-unit">ms</span>
        <button type="button" class="sync-step-btn" data-delta="10" title="+10 ms">+</button>
      </span>`;
    const calTag = cal.calibrated ? `<span class="hw-sync-pill">Raum-Kalibriert</span>` : "";
    const curRole = cal.channel_pan || (sp.is_local ? "center" : "front_left");
    const roleOptions = [
      ["front_left", "FL · Vorne L"],
      ["center", "FC · Center"],
      ["front_right", "FR · Vorne R"],
      ["rear_left", "RL · Hinten L"],
      ["rear_right", "RR · Hinten R"],
    ].map(([val, lbl]) => `<option value="${val}"${curRole === val ? " selected" : ""}>${lbl}</option>`).join("");

    card.innerHTML = `
      <div class="speaker-top">
        <div class="speaker-check">✓</div>
        <div class="speaker-icon">${speakerIconSvg(sp.cast_type)}</div>
        <div class="speaker-meta">
          <div class="speaker-name-row">
            <span class="speaker-name"></span>
            <span class="state-tag ${tagClass}">${tagText}</span>
          </div>
          <div class="speaker-sub mono"></div>
        </div>
        ${removeBtnHtml}
      </div>
      <div class="speaker-controls">
        <button type="button" class="mute-btn${sp.muted ? " muted" : ""}" title="Stumm">
          ${sp.muted
            ? `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>`
            : `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>`
          }
        </button>
        <input type="range" class="range-slider sp-vol-slider" min="0" max="100" value="${volPct}" />
        <span class="mono vol-label">${volPct}%</span>
      </div>
      <div class="speaker-hw-row">
        <div class="hw-pills">
          <select class="role-select mono" title="5.0 Raum-Position">${roleOptions}</select>
          ${syncControlHtml}
          <span class="hw-spec-pill mono" title=""></span>
          ${calTag}
        </div>
        <button type="button" class="ping-btn" title="Ping &amp; Testton abspielen">Ping</button>
      </div>
      ${sp.last_error ? `<div class="speaker-error"></div>` : ""}
    `;

    card.querySelector(".speaker-name").textContent = sp.name;
    const subHost = sp.is_local ? sp.model : `${sp.model} · ${sp.host}:${sp.port}`;
    card.querySelector(".speaker-sub").textContent = subHost;

    const hwPill = card.querySelector(".hw-spec-pill");
    hwPill.textContent = hw.summary || "Auto-DSP Profil aktiv";
    hwPill.title = hw.engineering_notes || "";

    if (sp.last_error) {
      card.querySelector(".speaker-error").textContent = sp.last_error;
    }

    card.querySelector(".speaker-top").addEventListener("click", (e) => {
      if (e.target.closest(".remove-manual-btn")) return;
      if (state.selectedSpeakerIds.has(sp.id)) {
        state.selectedSpeakerIds.delete(sp.id);
      } else {
        state.selectedSpeakerIds.add(sp.id);
      }
      renderSpeakers();
    });

    const removeBtn = card.querySelector(".remove-manual-btn");
    if (removeBtn) {
      removeBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        try {
          const endpoint = sp.is_local
            ? `/api/speakers/local/${encodeURIComponent(sp.id)}`
            : `/api/speakers/manual/${encodeURIComponent(sp.id)}`;
          const res = await api("DELETE", endpoint);
          state.selectedSpeakerIds.delete(sp.id);
          state.speakers = res.speakers || [];
          if (res.engine) state.engine = res.engine;
          renderSpeakers();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    }

    const slider = card.querySelector(".sp-vol-slider");
    const volLbl = card.querySelector(".vol-label");
    slider.addEventListener("input", () => {
      volLbl.textContent = `${slider.value}%`;
      clearTimeout(volumeTimers.get(sp.id));
      volumeTimers.set(
        sp.id,
        setTimeout(() => {
          api("POST", `/api/speakers/${encodeURIComponent(sp.id)}/volume`, {
            volume: Number(slider.value) / 100,
          }).catch((err) => showToast(err.message, true));
        }, 120)
      );
    });

    card.querySelector(".mute-btn").addEventListener("click", async () => {
      try {
        await api("POST", `/api/speakers/${encodeURIComponent(sp.id)}/mute`, {
          muted: !sp.muted,
        });
      } catch (err) {
        showToast(err.message, true);
      }
    });

    const roleSel = card.querySelector(".role-select");
    if (roleSel) {
      roleSel.addEventListener("change", async () => {
        try {
          const res = await api("POST", `/api/speakers/${encodeURIComponent(sp.id)}/role`, {
            channel_pan: roleSel.value,
          });
          if (res.speakers) state.speakers = res.speakers;
          if (res.engine) state.engine = res.engine;
          roleSel.blur();
          renderSpeakers();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    }

    const syncInput = card.querySelector(".sync-ms-input");
    const applyDelayLive = async (nextMs) => {
      const clamped = Math.max(0, Math.min(900, Math.round(Number(nextMs) || 0)));
      if (syncInput) syncInput.value = String(clamped);
      try {
        await api("POST", `/api/speakers/${encodeURIComponent(sp.id)}/delay`, { delay_ms: clamped });
      } catch (err) {
        showToast(err.message, true);
      }
    };
    if (syncInput) {
      syncInput.addEventListener("change", () => applyDelayLive(syncInput.value));
    }
    card.querySelectorAll(".sync-step-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const delta = Number(btn.dataset.delta || 0) * (e.shiftKey ? 5 : 1);
        applyDelayLive((Number(syncInput ? syncInput.value : effDelay) || 0) + delta);
      });
    });

    card.querySelector(".ping-btn").addEventListener("click", async () => {
      showToast(`Ping & Testton → ${sp.name}...`);
      try {
        const res = await api("POST", `/api/speakers/${encodeURIComponent(sp.id)}/ping`);
        const rtt = res.ping && res.ping.ok ? `${res.ping.avg_ms} ms` : "–";
        showToast(`${sp.name}: Ping ${rtt}`);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    list.appendChild(card);
  });

  renderAcousticEngine();
}

function appendLog(entry) {
  const box = $("logBox");
  const row = document.createElement("div");
  row.className = "log-line";
  const ts = document.createElement("span");
  ts.className = "log-ts";
  ts.textContent = entry.ts || "";
  const msg = document.createElement("span");
  msg.className = `log-msg ${entry.level || "info"}`;
  msg.textContent = entry.message || "";
  row.append(ts, msg);
  box.appendChild(row);
  while (box.childElementCount > 120) {
    box.removeChild(box.firstElementChild);
  }
  box.scrollTop = box.scrollHeight;
}

// ---------- Throttled, Zero-Reflow Audio Spectrum Visualizer ----------

const canvas = $("spectrumCanvas");
const ctx = canvas.getContext("2d");
const smoothBars = new Array(24).fill(0);
const peakCaps = new Array(24).fill(0);

const vuLeftFillEl = $("vuLeftFill");
const vuRightFillEl = $("vuRightFill");
const vuLeftPeakEl = $("vuLeftPeak");
const vuRightPeakEl = $("vuRightPeak");
const sigBadgeEl = $("signalBadge");
const metricBitrateEl = $("metricBitrate");
const metricClientsEl = $("metricClients");
const metricTimeEl = $("metricTime");
const globalStatusTextEl = $("globalStatusText");

let canvasW = 600;
let canvasH = 112;
let canvasDpr = window.devicePixelRatio || 1;
let cachedGrads = null;

function rebuildGradients(h) {
  const gLive = ctx.createLinearGradient(0, h, 0, 0);
  gLive.addColorStop(0, "#059669");
  gLive.addColorStop(0.65, "#10b981");
  gLive.addColorStop(0.88, "#34d399");
  gLive.addColorStop(1, "#f59e0b");

  const gPrev = ctx.createLinearGradient(0, h, 0, 0);
  gPrev.addColorStop(0, "#0284c7");
  gPrev.addColorStop(0.75, "#38bdf8");
  gPrev.addColorStop(1, "#a5f3fc");

  const gIdle = ctx.createLinearGradient(0, h, 0, 0);
  gIdle.addColorStop(0, "rgba(148, 163, 184, 0.25)");
  gIdle.addColorStop(1, "rgba(148, 163, 184, 0.35)");

  cachedGrads = { live: gLive, preview: gPrev, idle: gIdle };
}

function syncCanvasSize() {
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  canvasDpr = window.devicePixelRatio || 1;
  canvasW = Math.max(200, Math.floor(rect.width));
  canvasH = Math.max(80, Math.floor(rect.height));
  canvas.width = Math.round(canvasW * canvasDpr);
  canvas.height = Math.round(canvasH * canvasDpr);
  rebuildGradients(canvasH);
}

new ResizeObserver(() => {
  syncCanvasSize();
  renderVisualizerFrame();
}).observe(canvas);
syncCanvasSize();

let uiFocused = document.hasFocus();
let uiVisible = !document.hidden;
let rafId = null;
let lastDrawTs = 0;

let prevVuL = -1;
let prevVuR = -1;
let prevPkL = -1;
let prevPkR = -1;
let prevHasSig = null;
let prevBitrate = -1;
let prevClients = -1;
let prevTimeStr = "";
let prevGlobalLive = "";

function sendUiVisibility() {
  const active = uiVisible && uiFocused;
  document.body.classList.toggle("window-unfocused", !active);
  if (ws && ws.readyState === WebSocket.OPEN) {
    try {
      ws.send(JSON.stringify({ type: "ui_visibility", active }));
    } catch {}
  }
  scheduleVisualizer();
}

window.addEventListener("focus", () => { uiFocused = true; sendUiVisibility(); });
window.addEventListener("blur", () => { uiFocused = false; sendUiVisibility(); });
document.addEventListener("visibilitychange", () => { uiVisible = !document.hidden; sendUiVisibility(); });

function updateMeterDom() {
  const m = state.metrics;
  const vuL = Math.round((m.level_left || 0) * 100) / 100;
  const vuR = Math.round((m.level_right || 0) * 100) / 100;
  const pkL = Math.min(99, Math.round((m.peak_left || 0) * 100));
  const pkR = Math.min(99, Math.round((m.peak_right || 0) * 100));

  if (vuL !== prevVuL) {
    vuLeftFillEl.style.transform = `scaleX(${vuL})`;
    prevVuL = vuL;
  }
  if (vuR !== prevVuR) {
    vuRightFillEl.style.transform = `scaleX(${vuR})`;
    prevVuR = vuR;
  }
  if (pkL !== prevPkL) {
    vuLeftPeakEl.style.left = `${pkL}%`;
    prevPkL = pkL;
  }
  if (pkR !== prevPkR) {
    vuRightPeakEl.style.left = `${pkR}%`;
    prevPkR = pkR;
  }

  const hasSig = Boolean(m.running && !m.is_silence);
  if (hasSig !== prevHasSig) {
    sigBadgeEl.classList.toggle("active", hasSig);
    sigBadgeEl.textContent = hasSig ? t("signalActive") : t("silence");
    prevHasSig = hasSig;
  }

  const br = Math.round(m.bitrate_kbps || 0);
  if (br !== prevBitrate) {
    metricBitrateEl.textContent = `${br} kbps`;
    prevBitrate = br;
  }
  const cl = Number(m.client_count || 0);
  if (cl !== prevClients) {
    metricClientsEl.textContent = String(cl);
    prevClients = cl;
  }
  const tStr = formatDuration(m.elapsed_seconds || 0);
  if (tStr !== prevTimeStr) {
    metricTimeEl.textContent = tStr;
    prevTimeStr = tStr;
  }
  if (state.streaming) {
    const gStr = `${t("live")} · ${tStr}`;
    if (gStr !== prevGlobalLive) {
      globalStatusTextEl.textContent = gStr;
      prevGlobalLive = gStr;
    }
  } else {
    prevGlobalLive = "";
  }
}

function renderVisualizerFrame() {
  if (!cachedGrads) rebuildGradients(canvasH);
  const w = canvasW;
  const h = canvasH;

  ctx.setTransform(canvasDpr, 0, 0, canvasDpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = "rgba(255, 255, 255, 0.045)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = 1; i <= 3; i++) {
    const gy = Math.round((h / 4) * i) + 0.5;
    ctx.moveTo(0, gy);
    ctx.lineTo(w, gy);
  }
  ctx.stroke();

  const spec = state.metrics.spectrum || [];
  const count = 24;
  const gap = 5;
  const barW = Math.max(4, (w - gap * (count - 1)) / count);
  const active = Boolean(state.metrics.running);

  ctx.fillStyle = state.streaming ? cachedGrads.live : state.preview ? cachedGrads.preview : cachedGrads.idle;

  for (let i = 0; i < count; i++) {
    const target = active ? Math.max(0.02, spec[i] || 0) : 0.025;
    smoothBars[i] = smoothBars[i] + (target - smoothBars[i]) * 0.45;
    if (smoothBars[i] >= peakCaps[i]) {
      peakCaps[i] = smoothBars[i];
    } else {
      peakCaps[i] = Math.max(smoothBars[i], peakCaps[i] - 0.025);
    }

    const x = i * (barW + gap);
    const barH = Math.max(3, smoothBars[i] * (h - 10));
    const y = h - barH;
    ctx.fillRect(x, y, barW, barH);
  }

  if (active) {
    for (let i = 0; i < count; i++) {
      if (peakCaps[i] > 0.06) {
        const x = i * (barW + gap);
        const capY = h - peakCaps[i] * (h - 10) - 3;
        ctx.fillStyle = peakCaps[i] > 0.85 ? "#fbbf24" : "rgba(255,255,255,0.65)";
        ctx.fillRect(x, Math.max(2, capY), barW, 2);
      }
    }
  }

  updateMeterDom();
}

function drawSpectrumLoop(ts) {
  rafId = null;
  if (!uiVisible) return;

  const isRunning = state.streaming || state.preview || Boolean(state.metrics.running);
  if (!isRunning) {
    renderVisualizerFrame();
    return;
  }

  // Cap at 20 FPS when focused (instead of 280 FPS on high-Hz monitors),
  // and 2 FPS when unfocused in background (e.g., 2nd monitor during gaming).
  const minInterval = uiFocused ? 50 : 500;
  if (ts - lastDrawTs >= minInterval) {
    lastDrawTs = ts;
    renderVisualizerFrame();
  }
  rafId = requestAnimationFrame(drawSpectrumLoop);
}

function scheduleVisualizer() {
  if (!uiVisible) {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    return;
  }
  if (rafId === null) {
    lastDrawTs = 0;
    rafId = requestAnimationFrame(drawSpectrumLoop);
  }
}

// ---------- WebSocket Live Sync ----------

let ws = null;
function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${proto}//${location.host}/ws`);
  ws.onopen = () => {
    sendUiVisibility();
  };
  ws.onmessage = (ev) => {
    let data;
    try {
      data = JSON.parse(ev.data);
    } catch {
      return;
    }
    if (data.type === "metrics") {
      state.metrics = data.metrics || state.metrics;
      if (data.phone_mic) updatePhoneMicStatus(data.phone_mic);
      if (state.streaming !== Boolean(data.streaming) || state.preview !== Boolean(data.preview)) {
        state.streaming = Boolean(data.streaming);
        state.preview = Boolean(data.preview);
        updateStatusUI();
        scheduleVisualizer();
      }
      if (uiVisible) {
        updateEngineLiveChips();
        if (!uiFocused) updateMeterDom();
      }
    } else if (data.type === "speakers") {
      state.speakers = data.speakers || [];
      if (data.engine) state.engine = data.engine;
      renderSpeakers();
    } else if (data.type === "engine") {
      if (data.engine) state.engine = data.engine;
      renderAcousticEngine();
    } else if (data.type === "master_volume") {
      state.masterVolume = Number(data.master_volume ?? state.masterVolume);
      state.masterMuted = Boolean(data.master_muted);
      state.linkWindowsVolume = Boolean(data.link_windows_volume);
      if (data.win_volume) state.winVolume = data.win_volume;
      if (data.engine) state.engine = data.engine;
      updateMasterUI();
      renderAcousticEngine();
    } else if (data.type === "stream_state") {
      state.streaming = Boolean(data.streaming);
      if (data.speakers) state.speakers = data.speakers;
      if (data.engine) state.engine = data.engine;
      updateStatusUI();
      renderSpeakers();
    } else if (data.type === "cal_progress") {
      state.testingSpeakerId = data.active ? (data.speaker_id || null) : null;
      const banner = $("calLiveBanner");
      if (banner) {
        banner.textContent = data.label || "";
        banner.classList.toggle("hidden", !data.active || !data.label);
      }
      renderSpeakers();
    } else if (data.type === "log" && data.entry) {
      appendLog(data.entry);
    }
  };
  ws.onclose = () => {
    setTimeout(connectWebSocket, 1500);
  };
}

// ---------- Event Handlers ----------

$("engineToggleBtn").addEventListener("click", async () => {
  const next = state.engine.enabled === false;
  try {
    const res = await api("POST", "/api/engine/toggle", { enabled: next });
    if (res.engine) state.engine = res.engine;
    else state.engine.enabled = next;
    renderAcousticEngine();
    showToast(next ? "Auto Acoustic Engine aktiviert" : "Bypass aktiv (Rohsignal)");
  } catch (err) {
    showToast(err.message, true);
  }
});

$("streamToggleBtn").addEventListener("click", async () => {
  if (state.busy) return;
  if (state.streaming) {
    state.busy = true;
    updateStatusUI();
    try {
      const res = await api("POST", "/api/stream/stop");
      state.streaming = false;
      state.speakers = res.speakers || state.speakers;
      if (res.engine) state.engine = res.engine;
    } catch (err) {
      showToast(err.message, true);
    } finally {
      state.busy = false;
      updateStatusUI();
      renderSpeakers();
    }
    return;
  }

  const speakerIds = Array.from(state.selectedSpeakerIds);
  if (!speakerIds.length) {
    showToast(t("selectSpeakerFirst"), true);
    return;
  }

  const { deviceId, deviceName } = getSelectedAudioDevice();

  state.busy = true;
  updateStatusUI();
  try {
    const res = await api("POST", "/api/stream/start", {
      speaker_ids: speakerIds,
      device_id: deviceId,
      device_name: deviceName,
      stream_format: state.settings.stream_format || "cast_udp",
      target_delay_ms: state.settings.target_delay_ms ?? 120,
      opus_bitrate: state.settings.opus_bitrate || 256000,
      mp3_bitrate: state.settings.mp3_bitrate || 320,
    });
    state.streaming = Boolean(res.streaming);
    state.preview = false;
    state.speakers = res.speakers || state.speakers;
    if (res.engine) state.engine = res.engine;
  } catch (err) {
    showToast(err.message, true);
  } finally {
    state.busy = false;
    updateStatusUI();
    renderSpeakers();
  }
});

$("previewBtn").addEventListener("click", async () => {
  if (state.streaming) return;
  const { deviceId, deviceName } = getSelectedAudioDevice();
  try {
    const res = await api("POST", "/api/audio/preview", {
      enabled: !state.preview,
      device_id: deviceId,
      device_name: deviceName,
    });
    state.preview = Boolean(res.preview);
    updateStatusUI();
  } catch (err) {
    showToast(err.message, true);
  }
});

$("audioDeviceSelect").addEventListener("change", async () => {
  const { deviceId, deviceName } = getSelectedAudioDevice();
  state.settings.audio_device_id = deviceId;
  state.settings.audio_device_name = deviceName;
  await api("POST", "/api/settings", { audio_device_id: deviceId, audio_device_name: deviceName }).catch(() => {});
  if (state.preview) {
    await api("POST", "/api/audio/preview", { enabled: true, device_id: deviceId, device_name: deviceName }).catch(() => {});
  }
});

$("refreshDevicesBtn").addEventListener("click", async () => {
  try {
    const res = await api("GET", "/api/audio/devices");
    state.audioDevices = res.devices || [];
    renderAudioDevices();
  } catch (err) {
    showToast(err.message, true);
  }
});

let gainTimer = null;
$("gainSlider").addEventListener("input", () => {
  const val = Number($("gainSlider").value);
  $("gainValue").textContent = `${val}%`;
  state.settings.gain_percent = val;
  clearTimeout(gainTimer);
  gainTimer = setTimeout(() => {
    api("POST", "/api/audio/gain", { gain_percent: val }).catch(() => {});
  }, 80);
});

["fmtUdpBtn", "fmtWavBtn", "fmtMp3Btn"].forEach((id) => {
  $(id).addEventListener("click", async () => {
    const fmt = $(id).dataset.format;
    state.settings.stream_format = fmt;
    updateFormatUI();
    await api("POST", "/api/settings", { stream_format: fmt }).catch(() => {});
  });
});

let delayTimer = null;
$("targetDelaySlider").addEventListener("input", () => {
  const val = Number($("targetDelaySlider").value);
  $("targetDelayVal").textContent = `${val} ms`;
  state.settings.target_delay_ms = val;
  updateStatusUI();
  clearTimeout(delayTimer);
  delayTimer = setTimeout(() => {
    api("POST", "/api/settings", { target_delay_ms: val }).catch(() => {});
  }, 120);
});

document.querySelectorAll("#opusBitrateGroup .pill-opt").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const br = Number(btn.dataset.opus);
    state.settings.opus_bitrate = br;
    updateFormatUI();
    await api("POST", "/api/settings", { opus_bitrate: br }).catch(() => {});
  });
});

document.querySelectorAll("#bitrateGroup .pill-opt").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const br = Number(btn.dataset.br);
    state.settings.mp3_bitrate = br;
    updateFormatUI();
    await api("POST", "/api/settings", { mp3_bitrate: br }).catch(() => {});
  });
});

$("rescanBtn").addEventListener("click", async () => {
  const icon = $("rescanBtn").querySelector(".spin-target");
  icon.classList.add("spinning");
  try {
    const res = await api("POST", "/api/discover");
    state.speakers = res.speakers || state.speakers;
    if (res.engine) state.engine = res.engine;
    renderSpeakers();
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setTimeout(() => icon.classList.remove("spinning"), 900);
  }
});

$("toggleManualBtn").addEventListener("click", () => {
  $("manualSpeakerForm").classList.toggle("hidden");
  if (!$("manualSpeakerForm").classList.contains("hidden")) {
    $("manualHost").focus();
  }
});

$("manualSpeakerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const host = $("manualHost").value.trim();
  const name = $("manualName").value.trim();
  const port = Number($("manualPort").value || 8009);
  if (!host) return;
  try {
    const res = await api("POST", "/api/speakers/manual", { host, name, port });
    state.speakers = res.speakers || [];
    if (res.engine) state.engine = res.engine;
    if (res.speaker) state.selectedSpeakerIds.add(res.speaker.id);
    $("manualHost").value = "";
    $("manualName").value = "";
    $("manualSpeakerForm").classList.add("hidden");
    renderSpeakers();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Bluetooth / Echo Show 5 / Local Speaker Picker
async function refreshLocalOutputs() {
  try {
    const res = await api("GET", "/api/local-outputs");
    const sel = $("localOutputSelect");
    sel.innerHTML = "";
    (res.devices || []).forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.name;
      const badge = d.is_echo ? "🔊 ECHO · " : (d.is_bluetooth ? "📶 BT · " : "");
      const warn = d.is_handsfree ? " [Hands-Free – nicht empfohlen]" : "";
      opt.textContent = `${badge}${d.name} (${Math.round(d.sample_rate / 1000)} kHz)${warn}`;
      sel.appendChild(opt);
    });
  } catch (err) {
    showToast(err.message, true);
  }
}

$("toggleLocalBtn").addEventListener("click", () => {
  const panel = $("localSpeakerPanel");
  panel.classList.toggle("hidden");
  if (!panel.classList.contains("hidden")) {
    refreshLocalOutputs();
  }
});

$("refreshLocalOutputsBtn").addEventListener("click", refreshLocalOutputs);

$("openBtSettingsBtn").addEventListener("click", async () => {
  try {
    await api("POST", "/api/system/open-bluetooth");
    showToast("Windows Bluetooth-Einstellungen geöffnet – sage „Alexa, Bluetooth koppeln“.");
  } catch (err) {
    showToast(err.message, true);
  }
});

$("localSpeakerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const deviceName = $("localOutputSelect").value;
  if (!deviceName) return;
  const customName = $("localCustomName").value.trim();
  try {
    const res = await api("POST", "/api/speakers/local", {
      device_name: deviceName,
      name: customName || deviceName,
    });
    state.speakers = res.speakers || [];
    if (res.engine) state.engine = res.engine;
    if (res.speaker_id) state.selectedSpeakerIds.add(res.speaker_id);
    $("localCustomName").value = "";
    $("localSpeakerPanel").classList.add("hidden");
    renderSpeakers();
    showToast(`„${customName || deviceName}“ hinzugefügt & Auto-Profil geladen!`);
  } catch (err) {
    showToast(err.message, true);
  }
});

async function triggerFirewallSetup() {
  try {
    const res = await api("POST", "/api/firewall/add");
    state.firewall = res.firewall || state.firewall;
    updateFirewallUI();
    if (res.ok) showToast(t("fwOpen"));
  } catch (err) {
    showToast(err.message, true);
  }
}

$("addFirewallBtn").addEventListener("click", triggerFirewallSetup);
$("firewallBadgeBtn").addEventListener("click", () => {
  if (!state.firewall.exists) {
    triggerFirewallSetup();
  } else {
    showToast(`${t("fwOpen")} (TCP ${state.firewall.port})`);
  }
});

$("langToggleBtn").addEventListener("click", async () => {
  state.lang = state.lang === "de" ? "en" : "de";
  applyTranslations();
  await api("POST", "/api/settings", { language: state.lang }).catch(() => {});
});

// Master Volume & Windows-Sync Controls
let masterTimer = null;
$("masterVolSlider").addEventListener("input", () => {
  const val = Number($("masterVolSlider").value) / 100;
  state.masterVolume = val;
  $("masterVolValue").textContent = `${Math.round(val * 100)}%`;
  clearTimeout(masterTimer);
  masterTimer = setTimeout(async () => {
    try {
      const res = await api("POST", "/api/master/volume", {
        volume: val,
        muted: state.masterMuted,
      });
      if (res.engine) state.engine = res.engine;
      renderAcousticEngine();
    } catch (err) {
      showToast(err.message, true);
    }
  }, 85);
});

$("masterMuteBtn").addEventListener("click", async () => {
  state.masterMuted = !state.masterMuted;
  updateMasterUI();
  try {
    const res = await api("POST", "/api/master/volume", {
      volume: state.masterVolume,
      muted: state.masterMuted,
    });
    if (res.engine) state.engine = res.engine;
    renderAcousticEngine();
  } catch (err) {
    showToast(err.message, true);
  }
});

$("winLinkBtn").addEventListener("click", async () => {
  const next = !state.linkWindowsVolume;
  try {
    const res = await api("POST", "/api/master/link-windows", {
      enabled: next,
      auto_compensate_loopback: state.settings.auto_compensate_loopback !== false,
    });
    state.linkWindowsVolume = Boolean(res.link_windows_volume);
    state.masterVolume = Number(res.master_volume ?? state.masterVolume);
    state.masterMuted = Boolean(res.master_muted);
    if (res.win_volume) state.winVolume = res.win_volume;
    if (res.engine) state.engine = res.engine;
    updateMasterUI();
    renderAcousticEngine();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Room Calibration & Millisecond Auto-Sync Modal
function updatePhoneMicStatus(pm) {
  const box = $("phoneStatusBox");
  const txt = $("phoneStatusText");
  const db = $("phoneDbVal");
  if (!box || !pm) return;
  box.classList.toggle("connected", Boolean(pm.connected));
  if (pm.connected) {
    txt.textContent = `Smartphone verbunden (${pm.ip || "WLAN"})`;
    db.textContent = `${Number(pm.level_db ?? -90).toFixed(1)} dBFS`;
  } else {
    txt.textContent = "Warte auf Smartphone-Mikrofon...";
    db.textContent = "";
  }
}

async function openCalibrationModal() {
  $("calModal").classList.remove("hidden");
  try {
    const info = await api("GET", "/api/calibration/info");
    $("calQrSvg").innerHTML = info.qr_svg || "<p>HTTPS nicht verfügbar</p>";
    $("calPhoneUrl").textContent = info.phone_url || "";
    updatePhoneMicStatus(info.phone_mic);

    const winSel = $("calWinMicSelect");
    winSel.innerHTML = "";
    (info.windows_mics || []).forEach((m) => {
      const opt = document.createElement("option");
      opt.value = String(m.id);
      opt.textContent = `${m.name} (${Math.round(m.sample_rate / 1000)} kHz)`;
      winSel.appendChild(opt);
    });
  } catch (err) {
    showToast(err.message, true);
  }
}

function closeCalibrationModal() {
  $("calModal").classList.add("hidden");
}

$("openCalBtn").addEventListener("click", openCalibrationModal);
$("closeCalBtn").addEventListener("click", closeCalibrationModal);
$("closeCalFooterBtn").addEventListener("click", closeCalibrationModal);
$("calModal").addEventListener("click", (e) => {
  if (e.target === $("calModal")) closeCalibrationModal();
});

$("calMicSource").addEventListener("change", () => {
  $("winMicSelectWrap").classList.toggle("hidden", $("calMicSource").value !== "windows");
});

$("calWalkaroundBtn").addEventListener("click", async () => {
  const ids = Array.from(state.selectedSpeakerIds);
  if (!ids.length) { showToast(t("selectSpeakerFirst"), true); return; }
  showToast("Starte Sound-Check...");
  try {
    await api("POST", "/api/calibration/walkaround", { speaker_ids: ids });
    showToast("Sound-Check beendet.");
  } catch (err) {
    showToast(err.message, true);
  }
});

$("calResetBtn").addEventListener("click", async () => {
  try {
    const res = await api("POST", "/api/calibration/reset");
    if (res.speakers) state.speakers = res.speakers;
    if (res.engine) state.engine = res.engine;
    $("calResultsBox").classList.add("hidden");
    renderSpeakers();
    showToast("Raum-Kalibrierung zurückgesetzt (Hardware-Datenbank aktiv).");
  } catch (err) {
    showToast(err.message, true);
  }
});

$("calRunAutoBtn").addEventListener("click", async () => {
  const ids = Array.from(state.selectedSpeakerIds);
  if (!ids.length) { showToast(t("selectSpeakerFirst"), true); return; }
  const btn = $("calRunAutoBtn");
  btn.disabled = true;
  btn.textContent = "Messe Raum...";
  try {
    const micSrc = $("calMicSource").value;
    const winMicId = $("calWinMicSelect").value ? Number($("calWinMicSelect").value) : null;
    const res = await api("POST", "/api/calibration/auto", {
      speaker_ids: ids,
      mic_source: micSrc,
      windows_mic_id: winMicId,
      auto_apply: true,
    });
    if (res.speakers) state.speakers = res.speakers;
    if (res.engine) state.engine = res.engine;
    renderSpeakers();

    const box = $("calResultsBox");
    box.classList.remove("hidden");
    const rows = (res.measurements || []).map((m) => {
      const rec = (res.recommendations || {})[m.speaker_id] || {};
      const okBadge = m.ok ? "✓" : "!";
      const tiltStr =
        rec.room_low_db !== undefined
          ? `${rec.room_low_db >= 0 ? "+" : ""}${rec.room_low_db} / ${rec.room_high_db >= 0 ? "+" : ""}${rec.room_high_db} dB`
          : "–";
      return `<tr>
        <td>${okBadge} ${m.name}</td>
        <td class="mono">${m.ping_ms ?? "–"} ms</td>
        <td class="mono">${m.ok ? m.arrival_ms + " ms" : m.error}</td>
        <td class="mono">${m.ok ? m.spl_dbfs + " dB" : "–"}</td>
        <td class="mono">${rec.delay_ms !== undefined ? "+" + rec.delay_ms + " ms · " + Math.round((rec.trim || 1) * 100) + "%" : "–"}</td>
        <td class="mono">${tiltStr}</td>
      </tr>`;
    }).join("");
    box.innerHTML = `<table class="cal-table"><thead><tr><th>Lautsprecher</th><th>Ping</th><th>Laufzeit</th><th>Pegel</th><th>Auto-Sync</th><th>Raum-Korrektur</th></tr></thead><tbody>${rows}</tbody></table>`;
    showToast("Raum-Kalibrierung in Acoustic Engine übernommen!");
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Auto-Kalibrierung starten";
  }
});

// Settings Modal
function openSettings() {
  const sel = $("bindIpSelect");
  sel.innerHTML = "";
  const autoOpt = document.createElement("option");
  autoOpt.value = "auto";
  autoOpt.textContent = t("autoIp");
  sel.appendChild(autoOpt);
  state.networkInterfaces.forEach((iface) => {
    const opt = document.createElement("option");
    opt.value = iface.ip;
    opt.textContent = iface.label;
    sel.appendChild(opt);
  });
  sel.value = state.settings.bind_ip || "auto";
  $("portInput").value = state.settings.stream_port || 8787;
  const preroll = state.settings.preroll_ms ?? 80;
  $("prerollSlider").value = preroll;
  $("prerollVal").textContent = `${preroll} ms`;
  $("minimizeTrayCheckbox").checked = state.settings.minimize_to_tray !== false;
  $("autoCompensateCheckbox").checked = state.settings.auto_compensate_loopback !== false;
  $("settingsModal").classList.remove("hidden");
}

function closeSettings() {
  $("settingsModal").classList.add("hidden");
}

$("openSettingsBtn").addEventListener("click", openSettings);
$("closeSettingsBtn").addEventListener("click", closeSettings);
$("cancelSettingsBtn").addEventListener("click", closeSettings);
$("settingsModal").addEventListener("click", (e) => {
  if (e.target === $("settingsModal")) closeSettings();
});
$("prerollSlider").addEventListener("input", () => {
  $("prerollVal").textContent = `${$("prerollSlider").value} ms`;
});

$("saveSettingsBtn").addEventListener("click", async () => {
  const patch = {
    bind_ip: $("bindIpSelect").value,
    stream_port: Number($("portInput").value || 8787),
    preroll_ms: Number($("prerollSlider").value || 80),
    minimize_to_tray: $("minimizeTrayCheckbox").checked,
    auto_compensate_loopback: $("autoCompensateCheckbox").checked,
  };
  try {
    const res = await api("POST", "/api/settings", patch);
    state.settings = res.settings;
    closeSettings();
    showToast(t("settingsSaved"));
  } catch (err) {
    showToast(err.message, true);
  }
});

// ---------- Bootstrap ----------

async function init() {
  try {
    const data = await api("GET", "/api/state");
    state.settings = data.settings || {};
    state.lang = state.settings.language === "en" ? "en" : "de";
    state.streaming = Boolean(data.streaming);
    state.preview = Boolean(data.preview);
    state.speakers = data.speakers || [];
    if (data.engine) state.engine = data.engine;
    state.masterVolume = Number(state.settings.master_volume ?? 0.75);
    state.masterMuted = Boolean(state.settings.master_muted);
    state.linkWindowsVolume = Boolean(state.settings.link_windows_volume);
    state.winVolume = data.win_volume || { available: true };
    state.audioDevices = data.audio_devices || [];
    state.networkInterfaces = data.network_interfaces || [];
    state.firewall = data.firewall || { exists: false, port: data.app?.port || 8787 };

    const primaryNet = state.networkInterfaces.find((i) => i.is_primary) || state.networkInterfaces[0];
    $("lanIpChip").textContent = primaryNet
      ? `LAN: ${primaryNet.ip}:${data.app?.port || 8787}`
      : `Port ${data.app?.port || 8787}`;

    const gain = state.settings.gain_percent ?? 100;
    $("gainSlider").value = gain;
    $("gainValue").textContent = `${gain}%`;

    (data.logs || []).forEach(appendLog);

    updateFormatUI();
    updateMasterUI();
    applyTranslations();
    connectWebSocket();
    scheduleVisualizer();
  } catch (err) {
    showToast(`Init error: ${err.message}`, true);
  }
}

init();
