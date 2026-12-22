// Shared by all views: translations, messages, requests and background jobs.

export const $ = (id) => document.getElementById(id);

// --- Translations ---------------------------------------------------------------------------------

const catalogs = {};
export const locale = { lang: "en" };

export async function loadCatalogs() {
  for (const lang of ["en", "tr"]) catalogs[lang] = await (await fetch(`/locales/${lang}.json`)).json();
}

export function t(key, values = {}) {
  const text = catalogs[locale.lang][key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

export const number = (value, digits) =>
  value.toLocaleString(locale.lang, { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function translatePage() {
  document.documentElement.lang = locale.lang;
  document.title = `VoiceForge — ${t("app.tagline")}`;
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-label]")) el.setAttribute("aria-label", t(el.dataset.i18nLabel));
}

/** Settings that are kept for the next visit. Works without them if the browser refuses to store anything. */
export const memory = {
  get(key) {
    try {
      return localStorage.getItem(`voiceforge.${key}`);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`voiceforge.${key}`, value);
    } catch {}
  }
};

// --- Messages -------------------------------------------------------------------------------------

let toastTimer;
export function notify(text, isError = false) {
  const el = $("toast");
  el.textContent = text;
  el.classList.toggle("error", isError);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), isError ? 8000 : 4000);
}

export function notifyError(err) {
  notify(err instanceof ApiError ? err.message : t("error.offline"), true);
  if (!(err instanceof ApiError)) console.error(err);
}

export function element(tag, properties = {}, ...children) {
  const el = Object.assign(document.createElement(tag), properties);
  el.append(...children);
  return el;
}

// --- Requests -------------------------------------------------------------------------------------

export class ApiError extends Error {
  constructor(code, detail = "") {
    const known = t(`error.${code}`);
    // "invalid_request" covers many cases, so the exact reason from the server is added.
    super(code === "invalid_request" ? `${known} ${detail}` : known);
    this.code = code;
  }
}

export const limits = { uploadBytes: Infinity, modelBytes: Infinity, items: Infinity };

/** Sends JSON, or a file as it is. Returns the response; throws ApiError with a translated message. */
export async function request(method, path, body) {
  const isFile = body instanceof Blob;
  if (isFile && body.size > (path.startsWith("/api/models") ? limits.modelBytes : limits.uploadBytes)) {
    throw new ApiError("too_large");
  }
  const res = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": isFile ? "application/octet-stream" : "application/json" },
    body: body === undefined || isFile ? body : JSON.stringify(body)
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(data.error ?? "internal", data.message);
  }
  return res;
}

export const post = async (path, body) => (await request("POST", path, body)).json();

export function saveUrl(url, name) {
  element("a", { href: url, download: name }).click();
}

// --- Background jobs ------------------------------------------------------------------------------

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Starts a job, shows its progress in `box` and returns its final state, or null if it was cancelled. */
export async function runJob(box, start) {
  const bar = element("progress", { max: 1, value: 0, ariaLabel: t("job.progress") });
  const status = element("span", { className: "mono", textContent: t("job.preparing") });
  const cancel = element("button", { type: "button", className: "btn btn-sm", textContent: t("job.cancel"), disabled: true });
  box.replaceChildren(bar, status, cancel);
  box.hidden = false;
  try {
    let job = await start((done, total) => (status.textContent = t("job.uploading", { done, total })));
    cancel.disabled = false;
    cancel.onclick = () => {
      cancel.disabled = true;
      post(`/api/jobs/${job.id}/cancel`, {}).catch(notifyError);
    };
    while (job.status === "queued" || job.status === "running") {
      bar.max = job.total;
      bar.value = job.done;
      status.textContent = `${job.done} / ${job.total}`;
      await wait(250);
      job = await (await request("GET", `/api/jobs/${job.id}`)).json();
    }
    box.replaceChildren();
    if (job.errors.length) {
      const lines = job.errors.map((e) => element("li", { textContent: `${e.name ? `${e.name}: ` : ""}${t(`error.${e.code}`)}` }));
      box.append(element("ul", { className: "errors" }, ...lines));
    }
    box.hidden = !job.errors.length;
    if (job.status === "cancelled") {
      notify(t("job.cancelled"));
      return null;
    }
    if (job.status === "failed") throw new ApiError(job.errors.at(-1).code);
    return job;
  } catch (err) {
    if (box.contains(bar)) box.hidden = true;
    throw err;
  }
}
