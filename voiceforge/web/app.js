// Start, tabs, language and theme, and the speech and batch views.

import { $, element, limits, loadCatalogs, locale, memory, notify, notifyError, post, request, runJob, saveUrl, t, translatePage } from "./common.js";
import { draw, hasUnsavedWork, initEditor, openClip, readEffects, render } from "./editor.js";

let meta;
let speakers = [""];
let voiceSettings = {}; // By speaker: voice, rate, pitch
try {
  voiceSettings = JSON.parse(memory.get("voices")) ?? {};
} catch {}

// --- Tabs, language, theme ------------------------------------------------------------------------

function openTab(name) {
  for (const tab of document.querySelectorAll(".nav-tab")) {
    const active = tab.dataset.tab === name;
    tab.classList.toggle("active", active);
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
    $(`view-${tab.dataset.tab}`).hidden = !active;
  }
  draw();
}

function translateAll() {
  translatePage();
  $("btn-lang").textContent = locale.lang === "en" ? "Türkçe" : "English";
  $("btn-lang").lang = locale.lang === "en" ? "tr" : "en";
  $("btn-theme").textContent = t(document.documentElement.dataset.theme === "dark" ? "theme.light" : "theme.dark");
  for (const select of document.querySelectorAll(".formats")) {
    const chosen = select.value;
    const formats = [["wav:16", t("export.wav16")], ["wav:24", t("export.wav24")]];
    if (meta.tools.ffmpeg) for (const k of [128, 192, 320]) formats.push([`mp3:${k}`, `MP3 · ${k} kbit/s`]);
    select.replaceChildren(...formats.map(([value, textContent]) => element("option", { value, textContent })));
    if (chosen) select.value = chosen;
  }
  $("format-note").textContent = t(meta.tools.ffmpeg ? "source.withFfmpeg" : "source.withoutFfmpeg");
  render();
  showSpeakers();
  showModels();
}

const setTheme = (theme) => (document.documentElement.dataset.theme = theme);

// --- Speech ---------------------------------------------------------------------------------------

const languageName = (code) => {
  try {
    return new Intl.DisplayNames(locale.lang, { type: "language" }).of(code);
  } catch {
    return code;
  }
};

/** Settings of a speaker. Without own choice, speakers take turns with the voices in the language of the page. */
function settingsFor(speaker) {
  const known = voiceSettings[speaker];
  if (known && meta.voices.some((v) => v.id === known.voice)) return known;
  const own = meta.voices.filter((v) => v.language.startsWith(locale.lang));
  const suitable = own.length ? own : meta.voices;
  const voice = suitable[Math.max(0, speakers.indexOf(speaker)) % (suitable.length || 1)];
  return { voice: voice?.id ?? "", rate: 1, pitch: 0 };
}

function showSpeakers() {
  const rows = speakers.map((speaker, i) => {
    const settings = { ...settingsFor(speaker) };
    const update = () => {
      voiceSettings[speaker] = { ...settings };
      memory.set("voices", JSON.stringify(voiceSettings));
    };
    const field = (id, label, control, output) => {
      control.id = `${id}-${i}`;
      return element("div", { className: "field" }, element("label", { htmlFor: control.id }, label, ...(output ? [" ", output] : [])), control);
    };
    const voice = element("select", { className: "select" });
    for (const v of meta.voices) {
      const engine = v.engine === "piper" ? " · Piper" : "";
      voice.append(element("option", { value: v.id, textContent: `${v.name} (${languageName(v.language)})${engine}` }));
    }
    voice.value = settings.voice;
    const slider = (key, min, max, stepSize, format) => {
      const output = element("output", { className: "mono", textContent: format(settings[key]) });
      const input = element("input", { type: "range", min, max, step: stepSize });
      input.value = settings[key];
      input.oninput = () => {
        settings[key] = Number(input.value);
        output.textContent = format(settings[key]);
        update();
      };
      return [input, output];
    };
    const [rate, rateText] = slider("rate", 0.5, 2, 0.05, (v) => `${v.toFixed(2)}×`);
    const [pitch, pitchText] = slider("pitch", -50, 50, 5, (v) => `${v > 0 ? "+" : ""}${v} %`);
    const hasPitch = () => meta.voices.find((v) => v.id === voice.value)?.pitch ?? false;
    pitch.disabled = !hasPitch();
    voice.onchange = () => {
      settings.voice = voice.value;
      if (!hasPitch()) {
        settings.pitch = pitch.value = 0;
        pitchText.textContent = "0 %";
      }
      pitch.disabled = !hasPitch();
      update();
    };
    return element(
      "fieldset",
      { className: "speaker" },
      element("legend", { textContent: speaker || t(speakers.length > 1 ? "voice.others" : "voice.voice") }),
      field("voice", t("voice.voice"), voice),
      field("rate", t("voice.rate"), rate, rateText),
      field("pitch", t("voice.pitch"), pitch, pitchText)
    );
  });
  $("speakers").replaceChildren(...rows);
  $("btn-speak").disabled = $("btn-many").disabled = !meta.voices.length;
}

let scriptTimer;
let scriptRequest = 0;
function scriptChanged() {
  memory.set("script", $("in-script").value);
  clearTimeout(scriptTimer);
  scriptTimer = setTimeout(readScript, 300);
}

async function readScript() {
  const id = ++scriptRequest;
  let found = [""];
  try {
    if ($("in-script").value.trim()) found = (await post("/api/script", { text: $("in-script").value })).speakers;
  } catch {} // An empty or too long script is reported when it is spoken
  if (id !== scriptRequest) return;
  if (JSON.stringify(found) !== JSON.stringify(speakers)) {
    speakers = found;
    showSpeakers();
  }
}

const spokenWith = (names) => ({
  voices: Object.fromEntries([...new Set(["", ...names])].map((name) => [name, settingsFor(name)])),
  paragraph_pause_ms: Math.max(0, Math.min(10, Number($("in-pause").value) || 0)) * 1000,
  gpu: $("chk-gpu").checked
});

const outputFormat = (id) => {
  const [format, quality] = $(id).value.split(":");
  return { format, [format === "mp3" ? "kbps" : "bit_depth"]: Number(quality) };
};

/** Runs a job of one of the two views; meanwhile its buttons are off. */
async function withJob(box, buttons, start, finish) {
  buttons.forEach((id) => ($(id).disabled = true));
  try {
    const job = await runJob($(box), start);
    if (job) await finish(job);
  } catch (err) {
    notifyError(err);
  } finally {
    buttons.forEach((id) => ($(id).disabled = false));
  }
}

const saveZip = (name) => (job) => {
  saveUrl(`/api/jobs/${job.id}/download`, name);
  notify(t("job.done", { count: job.result.files }));
};

const voiceButtons = ["btn-speak", "btn-many"];

function speakScript() {
  const text = $("in-script").value;
  if (hasUnsavedWork() && !confirm(t("source.replace"))) return;
  return withJob(
    "job-voice",
    voiceButtons,
    async () => {
      const found = (await post("/api/script", { text })).speakers;
      return post("/api/speech", { items: [{ name: "speech", text }], ...spokenWith(found) });
    },
    async (job) => {
      await openClip(job.result.clip, t("voice.fileName"));
      openTab("editor");
    }
  );
}

function speakMany() {
  const files = [...$("in-texts").files];
  return withJob(
    "job-voice",
    voiceButtons,
    async () => {
      const items = [];
      for (const file of files) items.push({ name: file.name, text: await readText(file) });
      if (!items.length) items.push({ name: t("voice.fileName"), text: $("in-script").value });
      const names = new Set();
      for (const item of items) for (const name of (await post("/api/script", { text: item.text })).speakers) names.add(name);
      const split = $("chk-split").checked;
      return post("/api/speech", { items, target: "zip", split, ...spokenWith(names), ...outputFormat("sel-many-format") });
    },
    saveZip("voiceforge-speech.zip")
  );
}

/** Text files from older Windows programs are not UTF-8 but use the Turkish code page. */
async function readText(file) {
  const bytes = await file.arrayBuffer();
  const [a, b] = new Uint8Array(bytes);
  if (a === 0xff && b === 0xfe) return new TextDecoder("utf-16le").decode(bytes);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1254").decode(bytes);
  }
}

// --- Voices and models ----------------------------------------------------------------------------

function showModels() {
  const own = meta.voices.filter((v) => v.engine === "windows");
  const turkish = own.some((v) => v.language.startsWith("tr"));
  $("voices-note").textContent = own.length
    ? t("models.windows", { count: own.length }) + (turkish ? "" : ` ${t("models.noTurkish")}`)
    : t("models.noWindows");
  $("piper-note").textContent = t(meta.tools.piper ? "models.piper" : "models.noPiper");
  $("gpu-field").hidden = !meta.tools.piper;
  $("models").replaceChildren(
    ...meta.models.map((m) => {
      const size = `${Math.max(1, Math.round(m.size / 1048576))} MB`;
      const detail = m.ready ? `${languageName(m.language)} · ${m.sample_rate} Hz · ${size}` : t("models.incomplete");
      const remove = element("button", { type: "button", className: "btn btn-sm", textContent: t("models.delete"), ariaLabel: `${t("models.delete")}: ${m.name}` });
      remove.onclick = async () => {
        if (!confirm(t("models.confirm", { name: m.name }))) return;
        try {
          await request("DELETE", `/api/models/${encodeURIComponent(m.name)}`);
          await refresh();
        } catch (err) {
          notifyError(err);
        }
      };
      const text = element("div", {}, element("strong", { textContent: m.name }), element("div", { className: "note", textContent: detail }));
      return element("li", {}, text, remove);
    })
  );
}

async function refresh(windows = false) {
  meta = await (await request("GET", `/api/meta${windows ? "?refresh=1" : ""}`)).json();
  Object.assign(limits, meta.limits);
  showSpeakers();
  showModels();
}

async function addModels(files) {
  $("btn-model").disabled = true;
  try {
    for (const file of files) await request("POST", `/api/models?name=${encodeURIComponent(file.name)}`, file);
    notify(t("models.added"));
  } catch (err) {
    notifyError(err);
  }
  await refresh().catch(notifyError);
  $("btn-model").disabled = false;
}

// --- Batch ----------------------------------------------------------------------------------------

function runBatch() {
  const files = [...$("in-batch").files];
  if (!files.length) return notify(t("batch.none"), true);
  if (files.length > limits.items) return notify(t("error.too_many"), true);
  return withJob(
    "job-batch",
    ["btn-batch"],
    async (uploading) => {
      const sent = [];
      for (const file of files) {
        uploading(sent.length + 1, files.length);
        sent.push({ name: file.name, id: (await post("/api/uploads", file)).id });
      }
      const effects = {
        ...readEffects("batch-"),
        target_sample_rate: Number($("sel-batch-rate").value) || null,
        target_channels: Number($("sel-batch-channels").value) || null
      };
      return post("/api/batch", { files: sent, effects, ...outputFormat("sel-batch-format") });
    },
    saveZip("voiceforge-batch.zip")
  );
}

// --- Start ----------------------------------------------------------------------------------------

async function start() {
  const wanted = new URLSearchParams(location.search);
  const lang = wanted.get("lang") ?? memory.get("lang") ?? navigator.language.slice(0, 2);
  locale.lang = lang === "tr" ? "tr" : "en";
  const system = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  setTheme((wanted.get("theme") ?? memory.get("theme") ?? system) === "light" ? "light" : "dark");
  await loadCatalogs();
  meta = await (await request("GET", "/api/meta")).json();
  Object.assign(limits, meta.limits);
  $("in-script").value = memory.get("script") ?? t("voice.example");
  initEditor();
  translateAll();
  readScript();

  for (const tab of document.querySelectorAll(".nav-tab")) tab.onclick = () => openTab(tab.dataset.tab);
  openTab("editor");
  $("btn-lang").onclick = () => {
    const untouched = $("in-script").value === t("voice.example");
    locale.lang = locale.lang === "en" ? "tr" : "en";
    memory.set("lang", locale.lang);
    if (untouched) $("in-script").value = t("voice.example");
    translateAll();
    readScript();
  };
  $("btn-theme").onclick = () => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
    memory.set("theme", document.documentElement.dataset.theme);
    translateAll();
  };
  for (const prefix of ["", "batch-"]) {
    for (const [name, unit] of [["denoise", " %"], ["highpass", " Hz"]]) {
      const input = $(`r-${prefix}${name}`);
      const show = () => ($(`v-${prefix}${name}`).textContent = input.value + unit);
      input.oninput = show;
      show();
    }
  }
  $("in-script").addEventListener("input", scriptChanged);
  $("btn-speak").onclick = speakScript;
  $("btn-many").onclick = speakMany;
  $("btn-batch").onclick = runBatch;
  $("btn-refresh").onclick = () => refresh(true).catch(notifyError);
  $("btn-model").onclick = () => $("in-model").click();
  $("in-model").onchange = () => {
    const files = [...$("in-model").files];
    $("in-model").value = "";
    if (files.length) addModels(files);
  };
  addEventListener("beforeunload", (ev) => {
    if (hasUnsavedWork()) ev.preventDefault();
  });
  document.body.dataset.ready = "true";
}

start().catch(notifyError);
