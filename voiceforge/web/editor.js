// The waveform view: open or record, select, cut, join, improve and save.

import { $, ApiError, notify, notifyError, number, post, request, saveUrl, t } from "./common.js";

let history = []; // Every edit makes a new clip on the server, so undo only shows an older one
let position = -1;
let selection = null; // Start and end in seconds
let audioUrl = null;
let saved = true;
let busy = false;
let recording = null;

const player = $("player");
const canvas = $("wave");
const current = () => history[position];
const duration = () => current()?.stats.duration_sec ?? 0;

export const hasUnsavedWork = () => !saved || recording !== null;

// --- Showing the clip -----------------------------------------------------------------------------

async function show() {
  const clip = current();
  selection = null;
  player.pause();
  render();
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  audioUrl = null;
  if (!clip) return player.removeAttribute("src");
  const blob = await (await request("GET", `/api/clips/${clip.id}/audio`)).blob();
  if (clip !== current()) return;
  audioUrl = URL.createObjectURL(blob);
  player.src = audioUrl;
}

export function render() {
  const clip = current();
  const s = clip?.stats;
  $("st-duration").textContent = s ? `${number(s.duration_sec, 2)} s` : "–";
  $("st-format").textContent = s ? `${s.sample_rate} Hz · ${s.channels === 1 ? "Mono" : "Stereo"}` : "–";
  $("st-peak").textContent = s ? `${number(s.peak_dbfs, 1)} dBFS` : "–";
  $("st-rms").textContent = s ? `${number(s.rms_dbfs, 1)} dBFS` : "–";
  $("wave-empty").hidden = Boolean(clip);
  for (const id of ["edit-tools", "effect-tools", "export-tools"]) $(id).disabled = !clip || busy;
  $("btn-undo").disabled = busy || position <= 0;
  $("btn-redo").disabled = busy || position >= history.length - 1;
  for (const id of ["btn-open", "btn-demo"]) $(id).disabled = busy || recording !== null;
  $("btn-record").textContent = t(recording ? "source.stop" : "source.record");
  $("btn-record").classList.toggle("recording", recording !== null);
  $("btn-record").disabled = busy;
  $("in-start").value = (selection?.[0] ?? 0).toFixed(2);
  $("in-end").value = (selection?.[1] ?? duration()).toFixed(2);
  document.body.classList.toggle("busy", busy);
  draw();
}

export function draw() {
  const ratio = devicePixelRatio || 1;
  const [width, height] = [canvas.clientWidth, canvas.clientHeight];
  if (!width) return; // The view is hidden
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const clip = current();
  if (!clip) return;
  const style = getComputedStyle(document.documentElement);
  const x = (seconds) => (seconds / duration()) * width;
  if (selection) {
    ctx.fillStyle = style.getPropertyValue("--accent-soft");
    ctx.fillRect(x(selection[0]), 0, x(selection[1]) - x(selection[0]), height);
  }
  ctx.fillStyle = style.getPropertyValue("--accent");
  const bars = Math.max(1, Math.floor(width / 3));
  for (let i = 0; i < bars; i++) {
    const from = Math.floor((i / bars) * clip.peaks.length);
    const to = Math.max(from + 1, Math.floor(((i + 1) / bars) * clip.peaks.length));
    const size = Math.max(1, Math.max(...clip.peaks.slice(from, to)) * (height - 8));
    ctx.fillRect(i * 3, (height - size) / 2, 2, size);
  }
  ctx.fillStyle = style.getPropertyValue("--accent-amber");
  ctx.fillRect(Math.min(width - 2, x(player.currentTime)), 0, 2, height);
}

// --- Changing the clip ----------------------------------------------------------------------------

/** Runs one change at a time and adds its result to the history. */
async function change(make, message, { fresh = false, name = "" } = {}) {
  if (busy) return;
  busy = true;
  render();
  try {
    const clip = await make();
    if (fresh) history = [];
    history = [...history.slice(0, position + 1), clip];
    position = history.length - 1;
    saved = false;
    if (name) $("in-name").value = name;
    notify(message());
    busy = false;
    await show();
  } catch (err) {
    notifyError(err);
  } finally {
    busy = false;
    render();
  }
}

/** A new recording replaces the current one, so ask if that one was never saved. */
const mayReplace = () => saved || !current() || confirm(t("source.replace"));

export const openClip = (clip, name) =>
  change(async () => clip, () => t("voice.done", { seconds: number(clip.stats.duration_sec, 1) }), { fresh: true, name });

const stem = (name) => name.replace(/\.[^.]+$/, "");

async function openFile(file) {
  if (!file || !mayReplace()) return;
  const loaded = () => t("source.loaded", { name: file.name });
  await change(() => post("/api/clips", file), loaded, { fresh: true, name: stem(file.name) });
}

const edit = (body, message) => change(() => post(`/api/clips/${current().id}/edit`, body), message);

function chosenRange() {
  const [start, end] = [Number($("in-start").value), Number($("in-end").value)];
  if (!(end > start)) {
    notify(t("error.bad_range"), true);
    return null;
  }
  return { start_ms: start * 1000, end_ms: Math.min(end, duration()) * 1000 };
}

export function readEffects(prefix) {
  const [mode, target] = $(`sel-${prefix}level`).value.split(":");
  return {
    denoise_strength: Number($(`r-${prefix}denoise`).value) / 100,
    highpass_hz: Number($(`r-${prefix}highpass`).value),
    normalize_mode: mode,
    ...(target ? { target_dbfs: Number(target) } : {})
  };
}

function step(by) {
  position += by;
  saved = false;
  show().catch(notifyError);
}

// --- Recording ------------------------------------------------------------------------------------

function wavFile(blocks, rate) {
  const frames = blocks.reduce((sum, block) => sum + block.length, 0);
  const view = new DataView(new ArrayBuffer(44));
  const text = (at, value) => [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + frames * 4, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 3, true); // 32-bit float, exactly what the microphone delivered
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 4, true);
  view.setUint16(32, 4, true);
  view.setUint16(34, 32, true);
  text(36, "data");
  view.setUint32(40, frames * 4, true);
  return new Blob([view, ...blocks], { type: "audio/wav" });
}

async function startRecording() {
  if (!mayReplace()) return;
  let stream;
  let context;
  busy = true;
  render();
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, autoGainControl: false } });
    context = new AudioContext();
    await context.audioWorklet.addModule("/recorder.js");
    const node = new AudioWorkletNode(context, "recorder", { numberOfOutputs: 0 });
    const blocks = [];
    node.port.onmessage = (ev) => blocks.push(ev.data);
    context.createMediaStreamSource(stream).connect(node);
    recording = { stream, context, blocks };
    player.pause();
    notify(t("source.recording"));
  } catch (err) {
    stream?.getTracks().forEach((track) => track.stop());
    context?.close();
    const missing = err.name === "NotFoundError" || err.name === "NotReadableError";
    notifyError(new ApiError(missing ? "no_microphone" : "microphone_refused"));
  }
  busy = false;
  render();
}

async function stopRecording() {
  const { stream, context, blocks } = recording;
  recording = null;
  const rate = context.sampleRate;
  stream.getTracks().forEach((track) => track.stop());
  await context.close();
  if (!blocks.length) return render();
  const name = t("source.recordingName");
  await change(() => post("/api/clips", wavFile(blocks, rate)), () => t("source.recorded"), { fresh: true, name });
}

// --- Events ---------------------------------------------------------------------------------------

function pickFile(input, action) {
  input.addEventListener("change", async () => {
    const [file] = input.files;
    input.value = ""; // The same file can be chosen again
    if (file) await action(file);
  });
}

export function initEditor() {
  $("btn-open").onclick = () => $("in-open").click();
  pickFile($("in-open"), openFile);
  $("btn-demo").onclick = () =>
    mayReplace() && change(() => post("/api/clips/demo", {}), () => t("source.demoLoaded"), { fresh: true, name: "demo" });
  $("btn-record").onclick = () => (recording ? stopRecording() : startRecording());

  $("btn-undo").onclick = () => step(-1);
  $("btn-redo").onclick = () => step(1);
  $("btn-trim").onclick = () => {
    const range = chosenRange();
    if (range) edit({ op: "trim", ...range }, () => t("wave.trimmed"));
  };
  $("btn-cut").onclick = () => {
    const range = chosenRange();
    if (range) edit({ op: "cut", ...range }, () => t("wave.wasCut"));
  };
  $("btn-join").onclick = () => $("in-join").click();
  pickFile($("in-join"), (file) =>
    change(async () => {
      const other = await post("/api/clips", file);
      const gap = Math.max(0, Number($("in-gap").value)) * 1000;
      return post(`/api/clips/${current().id}/edit`, { op: "join", other: other.id, gap_ms: gap });
    }, () => t("wave.joined", { name: file.name }))
  );
  $("btn-effects").onclick = () => edit({ op: "effects", ...readEffects("") }, () => t("fx.applied"));

  $("btn-export").onclick = async () => {
    const [format, quality] = $("sel-format").value.split(":");
    const name = $("in-name").value.trim() || "voiceforge";
    const query = new URLSearchParams({ format, name, [format === "mp3" ? "kbps" : "bits"]: quality });
    $("btn-export").disabled = true;
    try {
      const blob = await (await request("GET", `/api/clips/${current().id}/audio?${query}`)).blob();
      const url = URL.createObjectURL(blob);
      saveUrl(url, `${name}.${format}`);
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      saved = true;
    } catch (err) {
      notifyError(err);
    } finally {
      $("btn-export").disabled = false;
    }
  };

  // Selecting with the mouse or a finger; the two number fields do the same for the keyboard
  let anchor = null;
  const at = (ev) => {
    const box = canvas.getBoundingClientRect();
    return Math.max(0, Math.min(1, (ev.clientX - box.left) / box.width)) * duration();
  };
  canvas.addEventListener("pointerdown", (ev) => {
    if (!current() || busy) return;
    anchor = at(ev);
    canvas.setPointerCapture(ev.pointerId);
  });
  canvas.addEventListener("pointermove", (ev) => {
    if (anchor === null) return;
    const range = [Math.min(anchor, at(ev)), Math.max(anchor, at(ev))];
    selection = range[1] - range[0] > duration() / 200 ? range : null;
    render();
  });
  canvas.addEventListener("pointerup", () => {
    if (anchor === null) return;
    if (!selection || anchor < selection[0] || anchor > selection[1]) selection = null;
    if (audioUrl) player.currentTime = selection?.[0] ?? anchor;
    anchor = null;
    render();
  });
  canvas.addEventListener("pointercancel", () => (anchor = null));
  for (const id of ["in-start", "in-end"]) {
    $(id).addEventListener("change", () => {
      const [start, end] = [Number($("in-start").value), Math.min(duration(), Number($("in-end").value))];
      if (start >= 0 && end > start) selection = [start, end];
      draw();
    });
  }

  let stopAt = null;
  $("btn-play-range").onclick = () => {
    const range = chosenRange();
    if (!range || !audioUrl) return;
    player.currentTime = range.start_ms / 1000;
    stopAt = range.end_ms / 1000;
    player.play().catch(() => {});
  };
  player.addEventListener("pause", () => (stopAt = null));
  player.addEventListener("seeked", draw);
  player.addEventListener("play", function follow() {
    draw();
    if (stopAt !== null && player.currentTime >= stopAt) player.pause();
    if (!player.paused) requestAnimationFrame(follow);
  });
  new ResizeObserver(draw).observe(canvas);
  render();
}
