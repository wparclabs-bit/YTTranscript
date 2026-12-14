#!/usr/bin/env node
/**
 * Deterministic User Guide screenshot capture (dev-only).
 *
 * Serves the built frontend with `vite preview`, drives headless Microsoft
 * Edge over the Chrome DevTools Protocol using Node's built-in WebSocket,
 * and writes PNGs + manifest.json under docs/screenshots/.
 *
 * Everything renders from the offline MockBridge: no Python bridge, no
 * WebView2 profile, no DPAPI vault, no API keys, no user Output/ folder.
 *
 * Usage (after `cd frontend && npm run build`):
 *   node scripts/capture_user_guide_screens.mjs
 *
 * This file is dev tooling and is never packaged into the release ZIP.
 */
import { spawn, spawnSync, execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import net from "node:net";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const FRONTEND = join(ROOT, "frontend");
const DIST_INDEX = join(FRONTEND, "dist", "index.html");
const OUT_DIR = join(ROOT, "docs", "screenshots");
const VIEWPORT = { width: 1280, height: 820 };
const PREFERRED_DPR = 1.5;
const FALLBACK_DPR = 1;
const MAX_PNG_BYTES = 350 * 1024;
const FIXTURE_VERSION = "mockData@v1.13.0";

const EDGE_CANDIDATES = [
  process.env.EDGE_PATH,
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
].filter(Boolean);

const delay = (ms) => new Promise((done) => setTimeout(done, ms));

function edgePath() {
  const found = EDGE_CANDIDATES.find((candidate) => existsSync(candidate));
  if (!found) {
    throw new Error(
      "Microsoft Edge not found; set EDGE_PATH to msedge.exe before running.",
    );
  }
  return found;
}

function freePort() {
  return new Promise((done, fail) => {
    const server = net.createServer();
    server.unref();
    server.on("error", fail);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => done(port));
    });
  });
}

async function waitForHttp(url, timeoutMs = 20000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    try {
      const response = await fetch(url);
      if (response.ok) return response;
    } catch {
      // Server not up yet.
    }
    await delay(120);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

class Cdp {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Set();
    ws.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const entry = this.pending.get(message.id);
        if (!entry) return;
        this.pending.delete(message.id);
        if (message.error) entry.reject(new Error(message.error.message));
        else entry.resolve(message.result ?? {});
        return;
      }
      for (const listener of this.listeners) listener(message);
    });
  }

  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((done, fail) => {
      ws.addEventListener("open", done, { once: true });
      ws.addEventListener("error", fail, { once: true });
    });
    return new Cdp(ws);
  }

  send(method, params = {}, sessionId) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    this.ws.send(JSON.stringify(payload));
    return new Promise((resolvePromise, rejectPromise) => {
      this.pending.set(id, { resolve: resolvePromise, reject: rejectPromise });
    });
  }

  onEvent(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  waitEvent(method, { sessionId, timeoutMs = 20000 } = {}) {
    return new Promise((resolvePromise, rejectPromise) => {
      const timer = setTimeout(() => {
        off();
        rejectPromise(new Error(`Timed out waiting for CDP event ${method}`));
      }, timeoutMs);
      const off = this.onEvent((message) => {
        if (message.method !== method) return;
        if (sessionId && message.sessionId !== sessionId) return;
        clearTimeout(timer);
        off();
        resolvePromise(message.params ?? {});
      });
    });
  }

  close() {
    try {
      this.ws.close();
    } catch {
      // Already closed.
    }
  }
}

function pngHeader(buffer) {
  if (buffer.length < 24) return null;
  if (buffer[0] !== 0x89 || buffer[1] !== 0x50 || buffer[2] !== 0x4e || buffer[3] !== 0x47) {
    return null;
  }
  return { width: buffer.readUInt32BE(16), height: buffer.readUInt32BE(20) };
}

const SCREENS = [
  {
    id: "new-batch-dark",
    file: "01-new-batch-dark.png",
    caption: "New Batch in Mauve Dark, ready for YouTube URLs.",
    route: "?view=batch&theme=dark",
    waitFor: "document.body.innerText.includes('New Transcript Batch')",
  },
  {
    id: "new-batch-light",
    file: "02-new-batch-light.png",
    caption: "The same workspace in Light mode.",
    route: "?view=batch&theme=light",
    waitFor: "document.body.innerText.includes('New Transcript Batch')",
  },
  {
    id: "new-batch-bahasa-indonesia",
    file: "03-new-batch-bahasa-indonesia.png",
    caption: "Bilingual UI: the workspace with ?lang=id (Bahasa Indonesia).",
    route: "?view=batch&theme=dark&lang=id",
    waitFor: "document.body.innerText.includes('Batch Transkrip Baru')",
  },
  {
    id: "live-pipeline-token-usage",
    file: "04-live-pipeline-token-usage.png",
    caption: "Live Pipeline with expanded logs and the v1.13 token usage pill.",
    route: "?demo=summary&logs=1&view=pipeline",
    waitFor:
      "Boolean(document.querySelector('span[role=\"note\"]')) && document.body.innerText.includes('Done')",
    settleMs: 600,
    timeoutMs: 30000,
  },
  {
    id: "document-studio-diagram",
    file: "05-document-studio-diagram.png",
    caption: "Document Studio: editorial diagram and the token usage pill.",
    route: "?view=document&theme=dark",
    waitFor:
      "Boolean(document.querySelector('span[role=\"note\"]')) && document.body.innerText.includes('Incoterms')",
    settleMs: 1800,
    timeoutMs: 30000,
  },
  {
    id: "meta-summary-modal",
    file: "06-meta-summary-modal.png",
    caption: "Meta-Summary modal opened with two mock sources and a preflight.",
    route: "?demo=meta&theme=dark",
    waitFor:
      "Boolean(document.querySelector('[role=\"dialog\"]')) && !document.body.innerText.includes('Checking sources')",
    settleMs: 700,
    timeoutMs: 30000,
  },
  {
    id: "live-recorder",
    file: "07-live-recorder.png",
    caption: "Live WASAPI Meeting Recorder on the Live tab.",
    route: "?view=meetings&demo=recorder&theme=dark",
    waitFor: "document.body.innerText.includes('Live Recorder')",
    settleMs: 500,
  },
  {
    id: "import-media",
    file: "08-import-media.png",
    caption: "Meetings & Media import for local audio/video files.",
    route: "?view=meetings&theme=dark",
    waitFor: "document.body.innerText.includes('Import Media')",
    settleMs: 400,
  },
  {
    id: "watchlist",
    file: "09-watchlist.png",
    caption: "Watchlist with mock playlist and channel sources.",
    route: "?view=watchlist&theme=dark",
    waitFor: "document.body.innerText.includes('Watchlist') && document.body.innerText.includes('AI Deep Dives')",
    settleMs: 400,
  },
  {
    id: "manual-summarize",
    file: "10-manual-summarize.png",
    caption: "Manual Summarize with transcript selection and presets.",
    route: "?view=manual&theme=dark",
    waitFor: "document.body.innerText.includes('Manual Summarize')",
    settleMs: 400,
  },
  {
    id: "settings-ai-profiles",
    file: "11-settings-ai-profiles.png",
    caption: "Settings → AI Provider: multi-profile setup and the DPAPI vault.",
    route: "?settings=ai&theme=dark",
    waitFor: "Boolean(document.querySelector('[role=\"dialog\"]'))",
    settleMs: 500,
  },
  {
    id: "settings-transcription",
    file: "12-settings-transcription.png",
    caption: "Settings → Transcription: cloud STT providers and key status.",
    route: "?settings=transcription&theme=dark",
    waitFor: "Boolean(document.querySelector('[role=\"dialog\"]'))",
    settleMs: 500,
  },
  {
    id: "settings-whisper-local",
    file: "13-settings-whisper-local.png",
    caption: "Settings → Transcription: the Local whisper.cpp panel.",
    route: "?settings=transcription&theme=dark",
    action: [
      "radixSelect:Google Gemini->Local (whisper.cpp)",
      "scrollText:Runtime & hardware (whisper.cpp)",
    ],
    waitFor: "document.body.innerText.includes('Whisper') && Boolean(document.querySelector('[role=\"dialog\"]'))",
    settleMs: 700,
  },
  {
    id: "settings-presets",
    file: "14-settings-presets.png",
    caption: "Settings → Presets: the seven built-in prompt presets.",
    route: "?settings=presets&theme=dark",
    waitFor: "Boolean(document.querySelector('[role=\"dialog\"]'))",
    settleMs: 500,
  },
  {
    id: "settings-engine-appearance",
    file: "15-settings-engine-appearance.png",
    caption: "Settings → Engine & Appearance: theme, language, engine and updates.",
    route: "?settings=engine&theme=dark",
    waitFor: "Boolean(document.querySelector('[role=\"dialog\"]'))",
    settleMs: 500,
  },
  {
    id: "settings-exports",
    file: "16-settings-exports.png",
    caption: "Settings → Exports: PDF, Obsidian and Notion destinations.",
    route: "?settings=exports&theme=dark",
    waitFor: "Boolean(document.querySelector('[role=\"dialog\"]'))",
    settleMs: 500,
  },
  {
    id: "library-collapsed-rail",
    file: "17-library-collapsed-rail.png",
    caption: "The collapsed 60px Rail in the Document Studio.",
    route: "?view=document&theme=dark",
    action: "clickAria:Collapse Rail",
    waitFor: "Boolean(document.querySelector('nav[aria-label]'))",
    settleMs: 600,
  },
];

async function evaluate(cdp, sessionId, expression, { awaitPromise = false } = {}) {
  const result = await cdp.send(
    "Runtime.evaluate",
    { expression, awaitPromise, returnByValue: true },
    sessionId,
  );
  if (result.exceptionDetails) {
    throw new Error(
      `Runtime.evaluate failed: ${result.exceptionDetails.text ?? "unknown error"}`,
    );
  }
  return result.result?.value;
}

async function clickAt(cdp, sessionId, x, y) {
  const base = { x, y, button: "left", clickCount: 1 };
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseMoved", ...base }, sessionId);
  await cdp.send("Input.dispatchMouseEvent", { type: "mousePressed", ...base }, sessionId);
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseReleased", ...base }, sessionId);
  await delay(120);
}

async function waitForExpression(cdp, sessionId, expression, timeoutMs = 20000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const value = await evaluate(cdp, sessionId, expression).catch(() => false);
    if (value) return;
    await delay(120);
  }
  throw new Error(`Timed out waiting for: ${expression}`);
}

async function runAction(cdp, sessionId, action) {
  if (!action) return;
  const [kind, ...rest] = action.split(":");
  const value = rest.join(":");
  if (kind === "clickText") {
    const clicked = await evaluate(
      cdp,
      sessionId,
      `(() => {
        const nodes = [...document.querySelectorAll('button, [role="tab"], [role="radio"], [role="button"], label, a')];
        const target = nodes.find((node) => (node.textContent || '').includes(${JSON.stringify(value)}));
        if (!target) return false;
        target.click();
        return true;
      })()`,
    );
    if (!clicked) throw new Error(`clickText action found no element containing ${value}`);
  } else if (kind === "clickAria") {
    const clicked = await evaluate(
      cdp,
      sessionId,
      `(() => {
        const target = document.querySelector('[aria-label=${JSON.stringify(value)}]');
        if (!target) return false;
        target.click();
        return true;
      })()`,
    );
    if (!clicked) throw new Error(`clickAria action found no element labelled ${value}`);
  } else if (kind === "radixSelect") {
    const [from, to] = value.split("->");
    await waitForExpression(
      cdp,
      sessionId,
      `[...document.querySelectorAll('button, [role="combobox"]')].some((node) => (node.textContent || '').includes(${JSON.stringify(from)}))`,
      8000,
    );
    const point = await evaluate(
      cdp,
      sessionId,
      `(() => {
        const trigger = [...document.querySelectorAll('button, [role="combobox"]')]
          .find((node) => (node.textContent || '').includes(${JSON.stringify(from)}));
        if (!trigger) return null;
        const rect = trigger.getBoundingClientRect();
        return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
      })()`,
    );
    if (!point) throw new Error(`radixSelect found no trigger containing ${from}`);
    await clickAt(cdp, sessionId, point.x, point.y);
    await waitForExpression(
      cdp,
      sessionId,
      `[...document.querySelectorAll('[role="option"]')].some((node) => (node.textContent || '').includes(${JSON.stringify(to)}))`,
      5000,
    );
    const option = await evaluate(
      cdp,
      sessionId,
      `(() => {
        const node = [...document.querySelectorAll('[role="option"]')]
          .find((entry) => (entry.textContent || '').includes(${JSON.stringify(to)}));
        if (!node) return null;
        const rect = node.getBoundingClientRect();
        return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
      })()`,
    );
    if (!option) throw new Error(`radixSelect found no option containing ${to}`);
    await clickAt(cdp, sessionId, option.x, option.y);
    await delay(300);
    const selected = await evaluate(
      cdp,
      sessionId,
      `([...document.querySelectorAll('button, [role="combobox"]')].some((node) => (node.textContent || '').includes(${JSON.stringify(to)})))`,
    );
    if (!selected) throw new Error(`radixSelect did not switch to ${to}`);
  } else if (kind === "scrollText") {
    const scrolled = await evaluate(
      cdp,
      sessionId,
      `(() => {
        const node = [...document.querySelectorAll('span,div,h3,h4,p')]
          .find((entry) => (entry.textContent || '').trim() === ${JSON.stringify(value)});
        if (!node) return false;
        node.scrollIntoView({ block: 'center' });
        return true;
      })()`,
    );
    if (!scrolled) throw new Error(`scrollText found no element ${value}`);
    await delay(300);
  } else {
    throw new Error(`Unknown action: ${action}`);
  }
  await delay(250);
}

function taskkill(pid) {
  if (!pid) return;
  spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], {
    stdio: "ignore",
    windowsHide: true,
  });
}

async function main() {
  if (!existsSync(DIST_INDEX)) {
    throw new Error("frontend/dist is missing; run `cd frontend && npm run build` first.");
  }
  const edge = edgePath();
  const git = (args) =>
    execFileSync("git", args, { cwd: ROOT, encoding: "utf8" }).trim();
  const appCommit = git(["rev-parse", "HEAD"]);
  const appVersion = JSON.parse(
    await readFile(join(FRONTEND, "package.json"), "utf8"),
  ).version;

  await mkdir(OUT_DIR, { recursive: true });
  const profileDir = await mkdtemp(join(tmpdir(), "yttranscript-capture-"));
  const previewPort = await freePort();
  const cdpPort = await freePort();
  const viteBin = join(FRONTEND, "node_modules", "vite", "bin", "vite.js");

  let preview = null;
  let edgeProcess = null;
  let cdp = null;
  let sessionId = null;
  const screens = [];

  try {
    preview = spawn(
      process.execPath,
      [viteBin, "preview", "--host", "127.0.0.1", "--port", String(previewPort), "--strictPort"],
      { cwd: FRONTEND, stdio: ["ignore", "pipe", "pipe"], windowsHide: true },
    );
    preview.stderr.on("data", (chunk) => process.stderr.write(`[preview] ${chunk}`));
    await waitForHttp(`http://127.0.0.1:${previewPort}/`);

    edgeProcess = spawn(
      edge,
      [
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--mute-audio",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-background-networking",
        "--metrics-recording-only",
        `--user-data-dir=${profileDir}`,
        `--remote-debugging-port=${cdpPort}`,
        "about:blank",
      ],
      { stdio: "ignore", windowsHide: true },
    );

    await waitForHttp(`http://127.0.0.1:${cdpPort}/json/version`);
    const version = await (
      await fetch(`http://127.0.0.1:${cdpPort}/json/version`)
    ).json();
    cdp = await Cdp.connect(version.webSocketDebuggerUrl);

    const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
    ({ sessionId } = await cdp.send("Target.attachToTarget", {
      targetId,
      flatten: true,
    }));

    await cdp.send("Page.enable", {}, sessionId);
    await cdp.send("Runtime.enable", {}, sessionId);
    await cdp.send("Log.enable", {}, sessionId);
    await cdp.send(
      "Emulation.setDeviceMetricsOverride",
      {
        width: VIEWPORT.width,
        height: VIEWPORT.height,
        deviceScaleFactor: PREFERRED_DPR,
        mobile: false,
      },
      sessionId,
    );
    await cdp.send(
      "Emulation.setEmulatedMedia",
      { features: [{ name: "prefers-reduced-motion", value: "reduce" }] },
      sessionId,
    );

    const consoleErrors = [];
    cdp.onEvent((message) => {
      if (message.sessionId !== sessionId) return;
      if (message.method === "Runtime.exceptionThrown") {
        consoleErrors.push(
          message.params?.exceptionDetails?.exception?.description ??
            message.params?.exceptionDetails?.text ??
            "Uncaught exception",
        );
      } else if (message.method === "Runtime.consoleAPICalled") {
        if (message.params?.type === "error") {
          consoleErrors.push(
            (message.params.args ?? [])
              .map((arg) => arg.value ?? arg.description ?? "")
              .join(" "),
          );
        }
      } else if (message.method === "Log.entryAdded") {
        const entry = message.params?.entry;
        if (entry?.level === "error" && !/favicon\.ico/.test(entry.url ?? "")) {
          consoleErrors.push(`${entry.text}${entry.url ? ` (${entry.url})` : ""}`);
        }
      }
    });

    for (const screen of SCREENS) {
      consoleErrors.length = 0;
      const url = `http://127.0.0.1:${previewPort}/index.html${screen.route}`;
      const loaded = cdp.waitEvent("Page.loadEventFired", { sessionId });
      await cdp.send("Page.navigate", { url }, sessionId);
      await loaded;
      await waitForExpression(
        cdp,
        sessionId,
        "document.readyState === 'complete' && Boolean(document.querySelector('#root')?.children.length)",
        15000,
      );
      await evaluate(
        cdp,
        sessionId,
        "document.fonts.ready.then(() => true)",
        { awaitPromise: true },
      );
      await evaluate(
        cdp,
        sessionId,
        `(() => {
          const style = document.createElement('style');
          style.textContent = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
          document.head.appendChild(style);
          return true;
        })()`,
      );
      const actions = Array.isArray(screen.action)
        ? screen.action
        : screen.action
          ? [screen.action]
          : [];
      for (const action of actions) await runAction(cdp, sessionId, action);
      if (screen.waitFor) {
        await waitForExpression(
          cdp,
          sessionId,
          screen.waitFor,
          screen.timeoutMs ?? 20000,
        );
      }
      await delay(screen.settleMs ?? 350);

      const overlay = await evaluate(
        cdp,
        sessionId,
        "Boolean(document.querySelector('vite-error-overlay')) || document.body.innerText.includes('Internal Server Error')",
      );
      if (overlay) throw new Error(`${screen.id}: Vite error overlay is visible`);
      if (consoleErrors.length) {
        throw new Error(
          `${screen.id}: console errors:\n${consoleErrors.join("\n")}`,
        );
      }

      const capture = await cdp.send(
        "Page.captureScreenshot",
        { format: "png", fromSurface: true, captureBeyondViewport: false },
        sessionId,
      );
      let buffer = Buffer.from(capture.data, "base64");
      let dpr = PREFERRED_DPR;
      if (buffer.length > MAX_PNG_BYTES) {
        dpr = FALLBACK_DPR;
        await cdp.send(
          "Emulation.setDeviceMetricsOverride",
          {
            width: VIEWPORT.width,
            height: VIEWPORT.height,
            deviceScaleFactor: dpr,
            mobile: false,
          },
          sessionId,
        );
        await delay(250);
        const retry = await cdp.send(
          "Page.captureScreenshot",
          { format: "png", fromSurface: true, captureBeyondViewport: false },
          sessionId,
        );
        buffer = Buffer.from(retry.data, "base64");
        await cdp.send(
          "Emulation.setDeviceMetricsOverride",
          {
            width: VIEWPORT.width,
            height: VIEWPORT.height,
            deviceScaleFactor: PREFERRED_DPR,
            mobile: false,
          },
          sessionId,
        );
      }

      const header = pngHeader(buffer);
      if (!header) throw new Error(`${screen.id}: captured bytes are not a PNG`);
      if (buffer.length < 10 * 1024) {
        throw new Error(`${screen.id}: PNG is suspiciously small (${buffer.length} bytes)`);
      }
      await writeFile(join(OUT_DIR, screen.file), buffer);
      screens.push({
        id: screen.id,
        file: screen.file,
        caption: screen.caption,
        route_params: screen.route,
        width: header.width,
        height: header.height,
        bytes: buffer.length,
        device_scale_factor: dpr,
        captured_at: new Date().toISOString(),
      });
      console.log(
        `captured ${screen.file} (${header.width}x${header.height}, ${(buffer.length / 1024).toFixed(1)} KB)`,
      );
    }

    const manifest = {
      generated_by: "scripts/capture_user_guide_screens.mjs",
      app_version: appVersion,
      app_commit: appCommit,
      fixture_version: FIXTURE_VERSION,
      viewport: VIEWPORT,
      device_scale_factor: PREFERRED_DPR,
      theme: "dark unless the route overrides it",
      language: "en unless ?lang=id",
      captured_at: new Date().toISOString(),
      screens,
    };
    await writeFile(
      join(OUT_DIR, "manifest.json"),
      `${JSON.stringify(manifest, null, 2)}\n`,
      "utf8",
    );
    console.log(`wrote ${screens.length} screenshots + manifest.json to docs/screenshots/`);
  } finally {
    cdp?.close();
    taskkill(edgeProcess?.pid);
    taskkill(preview?.pid);
    await delay(400);
    await rm(profileDir, { recursive: true, force: true }).catch(() => {});
  }
}

main().then(
  () => process.exit(0),
  (error) => {
    console.error(error?.stack ?? String(error));
    process.exit(1);
  },
);
