import {spawn} from "node:child_process";
import {mkdtemp, readFile, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [origin, output, chrome] = process.argv.slice(2);
if (!origin || !output || !chrome) throw new Error("Expected origin, output directory, and Chrome path.");
const profile = await mkdtemp(path.join(os.tmpdir(), "ygg-midgard-viewer-smoke-"));
const browser = spawn(chrome, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-proxy-server",
  "--remote-allow-origins=*", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank"],
{stdio: "ignore", windowsHide: true});
let ws;
try {
  let port;
  for (let i = 0; i < 100; i++) {
    try { port = Number((await readFile(path.join(profile, "DevToolsActivePort"), "utf8")).split(/\s+/)[0]); break; }
    catch { if (browser.exitCode !== null) throw new Error("Chrome exited before DevTools started."); await delay(100); }
  }
  if (!port) throw new Error("Chrome DevTools timed out.");
  const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  ws = new WebSocket(pages.find(item => item.type === "page").webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let sequence = 0;
  const pending = new Map();
  ws.onmessage = event => {
    const value = JSON.parse(event.data);
    if (!pending.has(value.id)) return;
    const request = pending.get(value.id); pending.delete(value.id);
    value.error ? request.reject(new Error(value.error.message)) : request.resolve(value.result);
  };
  const cdp = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence; pending.set(id, {resolve, reject}); ws.send(JSON.stringify({id, method, params}));
  });
  const evaluate = async expression => {
    const result = await cdp("Runtime.evaluate", {expression, awaitPromise: true, returnByValue: true});
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || "Browser evaluation failed.");
    return result.result?.value;
  };
  await cdp("Page.enable"); await cdp("Runtime.enable"); await cdp("Page.navigate", {url: origin});
  for (let i = 0; i < 120; i++) {
    if ((await evaluate("document.querySelector('#connection')?.textContent || ''")).includes("Local world online")) break;
    await delay(100);
  }
  const initial = await evaluate("({title:document.title,connection:document.querySelector('#connection')?.textContent,mode:document.querySelector('#world-layout')?.dataset.mode,feed:[...document.querySelectorAll('[data-feed]')].map(x=>x.textContent.trim()),inspector:[...document.querySelectorAll('[data-inspector]')].map(x=>x.textContent.trim()),map:!!document.querySelector('.map-card'),resident:!!document.querySelector('.presence')})");
  if (!initial.connection?.includes("Local world online") || initial.feed.length !== 3 || initial.inspector.length !== 3 || !initial.map || !initial.resident)
    throw new Error(`Midgard viewer did not render the expected world layout: ${JSON.stringify(initial)}`);

  const sizes = [];
  for (const [width, height] of [[1440, 900], [1366, 768], [390, 844], [320, 740]]) {
    await cdp("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: width < 700});
    await delay(180);
    const state = await evaluate("({viewport:innerWidth,document:document.documentElement.scrollWidth,modeButtons:[...document.querySelectorAll('[data-mode]:not([hidden])')].length,feedTabs:[...document.querySelectorAll('[data-feed]')].length})");
    sizes.push(state);
    if (state.document > state.viewport) throw new Error(`Page-level horizontal overflow: ${JSON.stringify(state)}`);
    if (width === 1440) await writeFile(path.join(output, "observer-1440x900.png"), Buffer.from((await cdp("Page.captureScreenshot", {format: "png"})).data, "base64"));
    if (width === 390) await writeFile(path.join(output, "observer-390x844.png"), Buffer.from((await cdp("Page.captureScreenshot", {format: "png"})).data, "base64"));
  }
  await cdp("Emulation.setDeviceMetricsOverride", {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false});
  await evaluate("document.querySelector('[data-mode=admin]').click()");
  for (let i = 0; i < 80; i++) {
    if (await evaluate("!!document.querySelector('a[href=\\\"/resident-computing/\\\"]')")) break;
    await delay(100);
  }
  const adminLink = await evaluate("({mode:document.querySelector('#world-layout')?.dataset.mode, label:document.querySelector('a[href=\\\"/resident-computing/\\\"]')?.textContent.trim()})");
  if (adminLink.mode !== "admin" || adminLink.label !== "Open resident computing")
    throw new Error(`Administrator navigation did not render: ${JSON.stringify(adminLink)}`);
  await evaluate("document.querySelector('a[href=\\\"/resident-computing/\\\"]').click()");
  for (let i = 0; i < 100; i++) {
    if (await evaluate("document.querySelector('h1')?.textContent.includes('Resident computing') && document.body.innerText.includes('No running Ginnungagap computer')")) break;
    await delay(100);
  }
  const computing = await evaluate("({title:document.title,heading:document.querySelector('h1')?.textContent,notice:document.querySelector('#notice')?.textContent,worlds:document.querySelector('#world')?.options.length})");
  if (!computing.heading?.includes("Resident computing") || computing.worlds !== 0)
    throw new Error(`Administrator computing workspace did not load an empty running-world inventory: ${JSON.stringify(computing)}`);
  await writeFile(path.join(output, "resident-computing-admin.png"), Buffer.from((await cdp("Page.captureScreenshot", {format: "png"})).data, "base64"));
  await writeFile(path.join(output, "browser-report.json"), JSON.stringify({browser: "Google Chrome headless, GPU disabled",
    origin, initial, responsive: sizes, adminLink, computing, checks: ["paused disposable mock world connected", "Events/Journal/Decisions feed rendered",
    "Resident/Place/Sky inspector rendered", "map and resident panels rendered", "no page-level horizontal overflow at all four viewports",
    "Administrator navigation exposes the resident-computing workspace", "authenticated resident-computing page loads with an honest empty running-world state"]}, null, 2) + "\n");
} finally {
  try { ws?.close(); } catch {}
  browser.kill();
  await new Promise(resolve => { if (browser.exitCode !== null) resolve(); else { browser.once("exit", resolve); setTimeout(resolve, 3000); } });
}
