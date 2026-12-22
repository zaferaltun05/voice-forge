// Drives the interface in Microsoft Edge: editing, recording (with the test microphone of the browser), speech,
// batch, and layout, names and contrast in both languages and themes.
// Usage: npm install --no-save playwright-core, then node scripts/ui-check.mjs [--screenshots] (writes docs/screenshots)
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const root = path.join(import.meta.dirname, "..");
// PLAYWRIGHT_CORE may point to a copy that is installed somewhere else.
const custom = process.env.PLAYWRIGHT_CORE;
const { chromium } = await import(custom ? pathToFileURL(path.join(custom, "index.mjs")).href : "playwright-core");
const shots = process.argv.includes("--screenshots") ? path.join(root, "docs/screenshots") : null;
fs.mkdirSync(path.join(root, "build"), { recursive: true });
const work = fs.mkdtempSync(path.join(root, "build", "ui-check-"));

const python = process.env.PYTHON ?? "python";
const made = spawn(python, ["-c", `
import sys
from pathlib import Path
from voiceforge.codecs import write_wav_bytes
from voiceforge.dsp import generate_demo_signal
out = Path(sys.argv[1])
(out / "röportaj <b>.wav".replace("<", "(").replace(">", ")")).write_bytes(write_wav_bytes(generate_demo_signal(44100, 3.0)))
(out / "short.wav").write_bytes(write_wav_bytes(generate_demo_signal(22050, 1.0)))
(out / "broken.wav").write_bytes(b"not audio")
(out / "eski.txt").write_bytes("Şu ağaç.\\n\\nİkinci paragraf.".encode("cp1254"))
(out / "voice.onnx").write_bytes(b"model")
(out / "voice.onnx.json").write_text('{"audio": {"sample_rate": 22050}, "language": {"code": "tr_TR"}}')
`, work], { cwd: root, stdio: "inherit" });
assert.equal(await new Promise((resolve) => made.once("exit", resolve)), 0);

const server = spawn(python, ["-m", "voiceforge.server", "--port", "0"], {
  cwd: root,
  env: { ...process.env, VOICEFORGE_DATA_DIR: path.join(work, "data"), VOICEFORGE_QUIET: "1" }
});
server.stderr.pipe(process.stderr);
const url = await new Promise((resolve, reject) => {
  server.stdout.on("data", (chunk) => {
    const match = /running at (\S+)/.exec(String(chunk));
    if (match) resolve(match[1]);
  });
  server.once("exit", () => reject(new Error("The server stopped.")));
});

const browser = await chromium.launch({
  channel: "msedge",
  args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"]
});
const problems = [];
const step = async (name, run) => {
  await run();
  console.log(`ok   ${name}`);
};

/** Finds text that is hard to read, cut off, outside the window or not translated, and controls without a name. */
const inspect = (page) =>
  page.evaluate(() => {
    const found = [];
    const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    const rgba = (color) => {
      canvas.clearRect(0, 0, 1, 1);
      canvas.fillStyle = color;
      canvas.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
      return [r, g, b, a / 255];
    };
    const over = (top, below) => [0, 1, 2].map((i) => top[i] * top[3] + below[i] * (1 - top[3]));
    const background = (element) => {
      const layers = [];
      for (let e = element; e; e = e.parentElement) {
        layers.push(rgba(getComputedStyle(e).backgroundColor));
        if (layers.at(-1)[3] === 1) break;
      }
      return layers.reverse().reduce((below, top) => over(top, below), [255, 255, 255]);
    };
    const luminance = (rgb) => {
      const [r, g, b] = rgb.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    for (const element of document.body.querySelectorAll("*")) {
      const box = element.getBoundingClientRect();
      if (box.width === 0 || element.tagName === "OPTION") continue;
      if (/^(BUTTON|INPUT|SELECT|TEXTAREA)$/.test(element.tagName)) {
        const name = element.getAttribute("aria-label") || element.labels?.[0]?.textContent || element.textContent;
        if (!name.trim()) found.push(`no name: ${element.id || element.outerHTML.slice(0, 60)}`);
      }
      if (box.right > innerWidth + 1) found.push(`outside: ${element.id || element.className || element.tagName}`);
      const text = [...element.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join("");
      if (!text || element.matches(":disabled, :disabled *")) continue;
      if (/^[a-z]+\.\w+$/.test(text)) found.push(`not translated: ${text}`);
      const below = background(element);
      const [a, b] = [luminance(over(rgba(getComputedStyle(element).color), below)), luminance(below)];
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (ratio < 4.5) found.push(`contrast ${ratio.toFixed(2)}: ${text.slice(0, 40)}`);
      const clips = getComputedStyle(element).overflowX === "hidden" && !element.title;
      if (clips && element.scrollWidth > element.clientWidth + 1) found.push(`cut off: ${text.slice(0, 40)}`);
    }
    if (document.documentElement.scrollWidth > innerWidth) found.push("page scrolls sideways");
    return found;
  });

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: "en-US" });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", (err) => problems.push(`page error: ${err.message}`));
  page.on("console", (msg) => {
    if (/Content Security Policy/.test(msg.text())) problems.push(msg.text());
  });
  let answer = true;
  const questions = [];
  page.on("dialog", (dialog) => {
    questions.push(dialog.type());
    return answer ? dialog.accept() : dialog.dismiss();
  });

  const button = (name) => page.getByRole("button", { name, exact: true });
  const tab = (name) => page.locator(".nav-tabs").getByRole("button", { name, exact: true }).click();
  const toast = (text) => page.locator("#toast:not([hidden])", { hasText: text }).waitFor();
  const file = (name) => path.join(work, name);
  const seconds = async () => parseFloat(await page.locator("#st-duration").textContent());
  const duration = (value) => page.waitForFunction((v) => parseFloat(document.getElementById("st-duration").textContent) === v, value);
  const open = async (query) => {
    await page.goto(`${url}/?${query}`);
    await page.locator("body[data-ready]").waitFor();
  };
  const save = async (click) => {
    const waiting = page.waitForEvent("download");
    await click();
    const download = await waiting;
    const target = file(`saved-${download.suggestedFilename()}`);
    await download.saveAs(target);
    return { name: download.suggestedFilename(), data: fs.readFileSync(target) };
  };

  await open("lang=en&theme=light");

  await step("nothing can be edited or saved before a recording is open", async () => {
    for (const name of ["Keep only selection", "Apply", "Save file", "Undo", "Redo"]) assert.ok(await button(name).isDisabled(), name);
  });

  await step("open, select with the mouse, delete, undo and redo", async () => {
    await page.locator("#in-open").setInputFiles(file("röportaj (b).wav"));
    await duration(3);
    assert.equal(await page.locator("#in-name").inputValue(), "röportaj (b)");
    const box = await page.locator("#wave").boundingBox();
    await page.mouse.move(box.x + box.width / 3, box.y + 50);
    await page.mouse.down();
    await page.mouse.move(box.x + (box.width * 2) / 3, box.y + 60, { steps: 4 });
    await page.mouse.up();
    assert.ok(Math.abs(Number(await page.locator("#in-start").inputValue()) - 1) < 0.02);
    assert.ok(Math.abs(Number(await page.locator("#in-end").inputValue()) - 2) < 0.02);
    await button("Delete selection").click();
    await toast("The selection was deleted.");
    assert.ok(Math.abs((await seconds()) - 2) < 0.03);
    await button("Undo").click();
    await duration(3);
    await button("Redo").click();
    await page.waitForFunction(() => parseFloat(document.getElementById("st-duration").textContent) < 2.1);
    await button("Undo").click();
    await duration(3);
  });

  await step("trim with the number fields, append a file with a pause", async () => {
    await page.getByLabel("From (s)").fill("0.5");
    await page.getByLabel("To (s)").fill("1.5");
    await button("Keep only selection").click();
    await duration(1);
    await page.getByLabel("Pause before it (s)").fill("0.25");
    await page.locator("#in-join").setInputFiles(file("short.wav"));
    await duration(2.25);
  });

  await step("the wrong order of start and end is explained and changes nothing", async () => {
    await page.getByLabel("From (s)").fill("2");
    await page.getByLabel("To (s)").fill("1");
    await button("Delete selection").click();
    await toast("The end must be after the start");
    assert.equal(await seconds(), 2.25);
    await page.getByLabel("From (s)").fill("0");
  });

  await step("playing only the selection stops at its end", async () => {
    await page.getByLabel("From (s)").fill("0.2");
    await page.getByLabel("To (s)").fill("0.6");
    await button("Play selection").click();
    await page.waitForFunction(() => !document.getElementById("player").paused);
    await page.waitForFunction(() => document.getElementById("player").paused);
    const time = await page.evaluate(() => document.getElementById("player").currentTime);
    assert.ok(time >= 0.6 && time < 0.9, String(time));
  });

  await step("effects reach the chosen loudness and can be undone", async () => {
    const before = await page.locator("#st-rms").textContent();
    await page.locator("#r-denoise").fill("70");
    await button("Apply").click();
    await toast("Applied.");
    assert.match(await page.locator("#st-rms").textContent(), /^-1[56]\.\d dBFS$/);
    await button("Undo").click();
    await page.waitForFunction((text) => document.getElementById("st-rms").textContent === text, before);
  });

  await step("saving as WAV and MP3 uses the given name", async () => {
    await page.getByLabel("File name").fill("Bölüm 1");
    const wav = await save(() => button("Save file").click());
    assert.equal(wav.name, "Bölüm 1.wav");
    assert.equal(wav.data.toString("latin1", 0, 4), "RIFF");
    if (await page.locator("#sel-format option[value='mp3:192']").count()) {
      await page.locator("#sel-format").selectOption("mp3:192");
      const mp3 = await save(() => button("Save file").click());
      assert.equal(mp3.name, "Bölüm 1.mp3");
      assert.ok(mp3.data.toString("latin1", 0, 3) === "ID3" || mp3.data[0] === 0xff);
    } else console.log("     MP3 not checked: FFmpeg is not installed");
  });

  await step("a broken file is explained and the open recording stays", async () => {
    await page.locator("#in-open").setInputFiles(file("broken.wav"));
    await toast("could not be read as audio");
    assert.equal(await seconds(), 2.25);
  });

  await step("record from the microphone; an unsaved recording is not replaced without a question", async () => {
    await button("Record from microphone").click();
    await toast("Recording…");
    await page.waitForTimeout(1200);
    await button("Stop recording").click();
    await toast("Recording added.");
    assert.ok((await seconds()) > 0.8);
    assert.doesNotMatch(await page.locator("#st-peak").textContent(), /-96/); // The test microphone beeps
    answer = false;
    questions.length = 0;
    await button("Try with a noisy test tone").click();
    assert.deepEqual(questions, ["confirm"]);
    assert.notEqual(await seconds(), 2);
    answer = true;
  });

  const voices = await page.evaluate(async () => (await (await fetch("/api/meta")).json()).voices);
  await tab("Voice-over");
  if (voices.length) {
    await step("a voice for each speaker; speech opens in the editor", async () => {
      await page.getByLabel("Script", { exact: true }).fill("Hello.\n\n[Ali] Merhaba.\n\n[Oya] Good bye.");
      await page.locator("fieldset.speaker").nth(2).waitFor();
      assert.deepEqual(await page.locator("fieldset.speaker legend").allTextContents(), ["Text without a name", "Ali", "Oya"]);
      const ali = page.locator("fieldset.speaker").nth(1);
      await ali.getByLabel("Voice").selectOption(voices.at(-1).id);
      await ali.getByLabel("Speed").fill("1.5");
      await button("Speak and open in editor").click();
      await toast("Voice-over ready");
      assert.ok((await seconds()) > 2);
      await tab("Voice-over");
      assert.equal(await ali.getByLabel("Speed").inputValue(), "1.5");
    });

    await step("separate files from an old text file with Turkish letters", async () => {
      await page.locator("#in-texts").setInputFiles(file("eski.txt"));
      const sent = page.waitForRequest((r) => r.url().endsWith("/api/speech"));
      const zip = await save(() => button("Speak and save ZIP").click());
      assert.equal((await sent).postDataJSON().items[0].text, "Şu ağaç.\n\nİkinci paragraf.");
      assert.match(zip.data.toString("latin1"), /eski-001\.wav[^]*eski-002\.wav/);
    });

    await step("a long job can be cancelled", async () => {
      await page.locator("#in-texts").setInputFiles([]);
      await page.getByLabel("Script", { exact: true }).fill("A sentence that takes a while. ".repeat(4000));
      await button("Speak and open in editor").click();
      await button("Cancel").click();
      await toast("Cancelled.");
      assert.ok(await button("Speak and open in editor").isEnabled());
      await page.getByLabel("Script", { exact: true }).fill("");
      await button("Speak and open in editor").click();
      await toast("no text to speak");
    });
  } else console.log("     Speech not checked: there are no Windows voices");

  await step("Piper voices can be added and deleted", async () => {
    await page.locator("#in-model").setInputFiles(file("voice.onnx"));
    await page.getByText("The matching .onnx.json file is missing.").waitFor();
    await page.locator("#in-model").setInputFiles(file("voice.onnx.json"));
    await page.getByText("Turkish (Türkiye) · 22050 Hz").waitFor();
    if (shots) fs.mkdirSync(shots, { recursive: true });
    await button("Delete: voice").click();
    await page.locator("#models li").waitFor({ state: "detached" });
  });

  await step("batch: equal names are kept, a broken file is listed", async () => {
    await tab("Many files");
    await button("Convert and save ZIP").click();
    await toast("Choose at least one audio file.");
    await page.locator("#in-batch").setInputFiles(["short.wav", "broken.wav", "röportaj (b).wav"].map(file));
    const zip = await save(() => button("Convert and save ZIP").click());
    assert.match(zip.data.toString("latin1"), /short\.wav/);
    assert.match(await page.locator("#job-batch").textContent(), /broken\.wav: This file could not be read as audio\./);
  });

  await step("language, theme and script are remembered", async () => {
    await tab("Voice-over");
    await page.getByLabel("Script", { exact: true }).fill("Kept text");
    await button("Türkçe").click();
    await button("Koyu tema").click();
    await page.goto(url);
    await page.locator("body[data-ready]").waitFor();
    assert.equal(await page.evaluate(() => `${document.documentElement.lang} ${document.documentElement.dataset.theme}`), "tr dark");
    assert.equal(await page.locator("#in-script").inputValue(), "Kept text");
    await page.evaluate(() => localStorage.clear());
  });

  await step("layout, contrast and names in two languages, two themes and three widths", async () => {
    for (const lang of ["en", "tr"]) {
      for (const theme of ["light", "dark"]) {
        await page.setViewportSize({ width: 1440, height: 900 });
        await page.evaluate(() => localStorage.clear());
        await open(`lang=${lang}&theme=${theme}`);
        const tabs = page.locator(".nav-tab");
        const speak = page.locator("#btn-speak");
        if (voices.length) {
          await tabs.nth(1).click();
          await speak.click();
          await page.locator("#view-editor:not([hidden])").waitFor();
        }
        for (const [index, name] of ["editor", "voice", "batch"].entries()) {
          await tabs.nth(index).click();
          for (const width of [390, 800, 1440]) {
            await page.setViewportSize({ width, height: 900 });
            const found = await inspect(page);
            assert.deepEqual(found, [], `${lang} ${theme} ${name} ${width}`);
          }
          if (shots && ((lang === "en") === (theme === "dark"))) {
            await page.locator("#toast").evaluate((el) => (el.hidden = true));
            await page.waitForTimeout(150);
            await page.screenshot({ path: path.join(shots, `${name}-${theme}-${lang}.png`) });
          }
        }
      }
    }
  });

  assert.deepEqual(problems, []);
  console.log("ok   no script errors");
} finally {
  await browser.close();
  server.kill();
  await new Promise((resolve) => (server.exitCode === null && server.signalCode === null ? server.once("exit", resolve) : resolve()));
  fs.rmSync(work, { recursive: true, force: true });
}
