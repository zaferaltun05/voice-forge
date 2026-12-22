const state = {
  lang: "en",
  theme: "dark",
  catalogs: {},
  currentWavB64: null,
  peaks: [],
  batchFiles: [],
  mediaRecorder: null
};

const canvas = document.getElementById("wave-canvas");
const ctx = canvas.getContext("2d");

function notify(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(notify._t);
  notify._t = setTimeout(() => (el.hidden = true), 3000);
}

function t(key) {
  return state.catalogs[state.lang]?.[key] ?? state.catalogs.en?.[key] ?? key;
}

function applyTranslations() {
  document.documentElement.lang = state.lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.getAttribute("data-i18n"));
  });
  document.getElementById("btn-lang").textContent = state.lang === "en" ? "TR" : "EN";
  document.getElementById("btn-theme").textContent = state.theme === "dark" ? t("theme.light") : t("theme.dark");
}

function drawWaveform(peaks) {
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Center baseline
  ctx.strokeStyle = state.theme === "dark" ? "rgba(255,255,255,0.12)" : "rgba(15,23,42,0.14)";
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w, h / 2);
  ctx.stroke();

  if (!peaks || peaks.length === 0) return;
  const barW = w / peaks.length;
  for (let i = 0; i < peaks.length; i++) {
    const val = peaks[i];
    const barH = Math.max(2, val * (h - 24));
    ctx.fillStyle = val > 0.85 ? "#F59E0B" : state.theme === "dark" ? "#10B981" : "#047857";
    ctx.fillRect(i * barW + 0.5, (h - barH) / 2, Math.max(1.5, barW - 1.2), barH);
  }
}

function setAudioPayload(data) {
  state.currentWavB64 = data.wav_b64;
  state.peaks = data.peaks || [];
  document.getElementById("audio-player").src = data.wav_b64;
  document.getElementById("st-dur").textContent = `${data.stats.duration_sec.toFixed(2)}s`;
  document.getElementById("st-sr").textContent = `${data.stats.sample_rate} Hz`;
  document.getElementById("st-peak").textContent = `${data.stats.peak_dbfs} dB`;
  document.getElementById("st-rms").textContent = `${data.stats.rms_dbfs} dB`;
  drawWaveform(state.peaks);
}

async function loadDemo() {
  const res = await fetch("/api/demo");
  const data = await res.json();
  setAudioPayload(data);
}

async function init() {
  const [en, tr, meta] = await Promise.all([
    fetch("/locales/en.json").then((r) => r.json()),
    fetch("/locales/tr.json").then((r) => r.json()),
    fetch("/api/meta").then((r) => r.json())
  ]);
  state.catalogs = { en, tr };

  const params = new URLSearchParams(window.location.search);
  if (params.get("theme") === "light") {
    state.theme = "light";
    document.documentElement.setAttribute("data-theme", "light");
  }
  if (params.get("lang") === "tr") state.lang = "tr";
  applyTranslations();

  // Populate TTS voices & engines
  const selVoice = document.getElementById("sel-voice");
  for (const v of meta.tts.sapi_voices || []) {
    selVoice.add(new Option(`${v.name} (${v.culture})`, v.name));
  }
  const engList = document.getElementById("tts-engine-list");
  for (const eng of meta.tts.engines || []) {
    const div = document.createElement("div");
    div.className = "engine-card";
    div.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center"><strong>${eng.name}</strong><span class="pill mono">${eng.status}</span></div><div class="panel-sub">${eng.languages} · ${eng.license}</div><div class="panel-sub">${eng.note}</div>`;
    engList.appendChild(div);
  }

  await loadDemo();
}

document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.onclick = () => {
    const target = btn.getAttribute("data-tab");
    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.getElementById("view-editor").style.display = target === "editor" ? "grid" : "none";
    document.getElementById("view-tts").style.display = target === "tts" ? "grid" : "none";
    document.getElementById("view-batch").style.display = target === "batch" ? "block" : "none";
  };
});

document.getElementById("btn-lang").onclick = () => {
  state.lang = state.lang === "en" ? "tr" : "en";
  applyTranslations();
};
document.getElementById("btn-theme").onclick = () => {
  state.theme = state.theme === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", state.theme);
  applyTranslations();
  drawWaveform(state.peaks);
};

document.getElementById("r-denoise").oninput = (e) => (document.getElementById("v-denoise").textContent = `${e.target.value}%`);
document.getElementById("r-hp").oninput = (e) => (document.getElementById("v-hp").textContent = `${e.target.value} Hz`);
document.getElementById("r-rate").oninput = (e) => (document.getElementById("v-rate").textContent = e.target.value);

document.getElementById("btn-demo").onclick = loadDemo;

function encodePcmWav(floatSamples, sampleRate) {
  const len = floatSamples.length;
  const buf = new ArrayBuffer(44 + len * 2);
  const v = new DataView(buf);
  const wr = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  wr(0, "RIFF"); v.setUint32(4, 36 + len * 2, true); wr(8, "WAVE"); wr(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sampleRate, true); v.setUint32(28, sampleRate * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); wr(36, "data"); v.setUint32(40, len * 2, true);
  for (let i = 0; i < len; i++) {
    const s = Math.max(-1, Math.min(1, floatSamples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return "data:audio/wav;base64," + btoa(bin);
}

let recCtx = null, recStream = null, recNode = null, recChunks = [];
document.getElementById("btn-rec").onclick = async () => {
  const btn = document.getElementById("btn-rec");
  if (recCtx) {
    recNode.disconnect(); recStream.getTracks().forEach((tr) => tr.stop());
    const sr = recCtx.sampleRate; await recCtx.close(); recCtx = null;
    btn.textContent = t("editor.record");
    const total = recChunks.reduce((a, b) => a + b.length, 0);
    const merged = new Float32Array(total);
    let off = 0; for (const c of recChunks) { merged.set(c, off); off += c.length; }
    recChunks = [];
    const res = await fetch("/api/process", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wav_b64: encodePcmWav(merged, sr), denoise_strength: 0, highpass_hz: 0, normalize_mode: "none" })
    });
    const data = await res.json();
    if (res.ok) { setAudioPayload(data); notify("Microphone recording loaded."); }
    return;
  }
  try {
    recStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recCtx = new AudioContext();
    const src = recCtx.createMediaStreamSource(recStream);
    recNode = recCtx.createScriptProcessor(4096, 1, 1);
    recChunks = [];
    recNode.onaudioprocess = (ev) => recChunks.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
    src.connect(recNode); recNode.connect(recCtx.destination);
    btn.textContent = t("editor.stopRecord");
  } catch {
    notify("Microphone permission denied or no capture device found.");
  }
};
document.getElementById("btn-load-wav").onclick = () => document.getElementById("input-wav").click();
document.getElementById("input-wav").onchange = (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  const r = new FileReader();
  r.onload = async () => {
    const res = await fetch("/api/process", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wav_b64: String(r.result), denoise_strength: 0, highpass_hz: 0, normalize_mode: "none" })
    });
    const data = await res.json();
    if (res.ok) setAudioPayload(data);
    else notify(data.error || "Failed to load WAV");
  };
  r.readAsDataURL(f);
};

document.getElementById("btn-apply").onclick = async () => {
  const norm = document.getElementById("sel-norm").value;
  const res = await fetch("/api/process", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      wav_b64: state.currentWavB64,
      denoise_strength: Number(document.getElementById("r-denoise").value) / 100,
      highpass_hz: Number(document.getElementById("r-hp").value),
      normalize_mode: norm,
      target_dbfs: norm === "rms" ? -16.0 : -1.0,
      trim_start_ms: Number(document.getElementById("in-tstart").value) || 0,
      trim_end_ms: Number(document.getElementById("in-tend").value) || 0
    })
  });
  const data = await res.json();
  if (res.ok) {
    setAudioPayload(data);
    notify("DSP chain applied.");
  } else {
    notify(data.error || "Processing failed");
  }
};

document.getElementById("btn-download").onclick = () => {
  if (!state.currentWavB64) return;
  const a = document.createElement("a");
  a.href = state.currentWavB64;
  a.download = "voiceforge-master.wav";
  a.click();
};

document.getElementById("btn-synth").onclick = async () => {
  const res = await fetch("/api/tts/synthesize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      text: document.getElementById("txt-tts").value,
      voice: document.getElementById("sel-voice").value || null,
      rate: Number(document.getElementById("r-rate").value)
    })
  });
  const data = await res.json();
  if (res.ok) {
    setAudioPayload(data);
    document.querySelector('[data-tab="editor"]').click();
    notify("Synthesized locally.");
  } else {
    notify(data.error || "TTS failed");
  }
};

document.getElementById("in-batch-wavs").onchange = async (e) => {
  state.batchFiles = [];
  for (const f of Array.from(e.target.files || [])) {
    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(String(r.result));
      r.readAsDataURL(f);
    });
    state.batchFiles.push({ name: f.name, wav_b64: b64 });
  }
};

document.getElementById("btn-batch-run").onclick = async () => {
  const res = await fetch("/api/batch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      files: state.batchFiles,
      denoise_strength: Number(document.getElementById("r-denoise").value) / 100,
      highpass_hz: Number(document.getElementById("r-hp").value),
      normalize_mode: document.getElementById("sel-norm").value,
      target_sample_rate: Number(document.getElementById("sel-bsr").value),
      target_channels: Number(document.getElementById("sel-bch").value)
    })
  });
  if (!res.ok) {
    notify("Batch conversion failed.");
    return;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "voiceforge-batch.zip";
  a.click();
  URL.revokeObjectURL(url);
  notify("Batch ZIP downloaded.");
};

init();
