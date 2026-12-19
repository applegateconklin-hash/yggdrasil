import {spawn} from "node:child_process";
import {mkdtemp, readFile, rm, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [origin, outputFolder, chromePath, pairingCode, worldA, worldB, worldC] = process.argv.slice(2);
if (![origin, outputFolder, chromePath, pairingCode, worldA, worldB, worldC].every(Boolean))
  throw new Error("Usage: node multi_world_watchtower_browser.mjs ORIGIN OUTPUT CHROME PAIRING_CODE WORLD_A WORLD_B WORLD_C");
const profile = await mkdtemp(path.join(os.tmpdir(), "ygg-multi-world-chrome-"));
const browser = spawn(chromePath, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--no-proxy-server", "--remote-allow-origins=*", "--remote-debugging-port=0",
  `--user-data-dir=${profile}`, "about:blank"], {stdio: "ignore", windowsHide: true});
let ws;
try {
  const portFile = path.join(profile, "DevToolsActivePort");
  let port;
  for (let i = 0; i < 100; i++) {
    try { port = Number((await readFile(portFile, "utf8")).split(/\s+/)[0]); break; }
    catch { if (browser.exitCode !== null) throw new Error(`Chrome exited (${browser.exitCode}).`); await delay(100); }
  }
  if (!port) throw new Error("Chrome DevTools did not become ready.");
  const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const page = pages.find(item => item.type === "page");
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let request = 0;
  const pending = new Map();
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      const handlers = pending.get(message.id); pending.delete(message.id);
      message.error ? handlers.reject(new Error(message.error.message)) : handlers.resolve(message.result);
    }
  };
  const cdp = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++request; pending.set(id, {resolve, reject}); ws.send(JSON.stringify({id, method, params}));
  });
  const evaluate = async expression => {
    const result = await cdp("Runtime.evaluate", {expression, awaitPromise: true, returnByValue: true});
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || "Browser evaluation failed.");
    return result.result?.value;
  };
  const waitFor = async (expression, label, timeout = 12000) => {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      const value = await evaluate(expression);
      if (value) return value;
      await delay(100);
    }
    throw new Error(`Timed out waiting for ${label}: ${await evaluate("document.body.innerText.slice(0,1600)")}`);
  };
  const click = async (selector, label) => {
    const ok = await evaluate(`(() => {const b=document.querySelector(${JSON.stringify(selector)}); if(!b||b.disabled)return false;b.click();return true})()`);
    if (!ok) throw new Error(`Cannot click ${label}.`);
  };
  await cdp("Page.enable"); await cdp("Runtime.enable");
  await cdp("Emulation.setDeviceMetricsOverride", {width: 1280, height: 900, deviceScaleFactor: 1, mobile: false});
  await cdp("Page.navigate", {url: origin + "/watchtower/"});
  await waitFor("document.querySelector('#pairing') && !document.querySelector('#pairing').hidden", "pairing form");
  await evaluate(`(() => {const c=document.querySelector('[name=code]');c.value=${JSON.stringify(pairingCode)};c.dispatchEvent(new Event('input',{bubbles:true}));const d=document.querySelector('[name=label]');d.value='Synthetic browser';d.dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('#pair-form button').click()})()`);
  await waitFor("document.querySelector('#pair-status')?.textContent.includes('Confirm')", "pairing request submission");
  await writeFile(path.join(outputFolder, "pairing-requested"), "pending\n");
  const approvalDeadline = Date.now() + 30000;
  while (Date.now() < approvalDeadline) {
    try { await readFile(path.join(outputFolder, "host-approved"), "utf8"); break; }
    catch { await delay(100); }
  }
  if (Date.now() >= approvalDeadline) throw new Error("Host approval signal did not arrive.");
  await click('#activate', "Check host approval");
  await waitFor("document.querySelector('#pairing')?.hidden", "host-approved session", 30000);
  await waitFor("document.querySelectorAll('[data-world-card]').length===3", "three world cards");
  const cardStates = await evaluate("[...document.querySelectorAll('[data-world-card]')].map(card=>({id:card.dataset.worldCard,state:card.querySelector('.state')?.textContent}))");
  const activeStates = new Set(["running", "waiting", "inference_in_progress"]);
  const activeWorlds = cardStates.filter(card => activeStates.has(card.state)).map(card => card.id);
  if (activeWorlds.length < 2) throw new Error(`Fewer than two disposable worlds reached an active state: ${JSON.stringify(cardStates)}`);
  const worlds = activeWorlds.slice(0, 2);
  await click('[data-view=administration]', "Administration");
  const selectWorld = async id => evaluate(`(() => {const s=document.querySelector('#world-select');s.value=${JSON.stringify(id)};s.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  const runtimeState = async id => evaluate(`document.querySelector('[data-runtime-world=${JSON.stringify(id)}]')?.textContent`);
  const lifecycle = async (id, action) => {
    await selectWorld(id);
    await waitFor(`document.querySelector('[data-lifecycle-action=${JSON.stringify(action)}]')?.disabled===false`, `${action} enabled for ${id}`);
    await click(`[data-lifecycle-action=${JSON.stringify(action)}]`, action);
    const expected = action === "pause" ? "paused" : action === "resume" ? "active" : action === "stop" ? "stopped" : null;
    if (expected === "active") await waitFor(`fetch('api/overview').then(r=>r.json()).then(o=>["running","waiting","inference_in_progress"].includes(o.worlds.find(w=>w.world===${JSON.stringify(id)})?.runtime.state))`, `${action} state for ${id}`);
    else if (expected) await waitFor(`fetch('api/overview').then(r=>r.json()).then(o=>o.worlds.find(w=>w.world===${JSON.stringify(id)})?.runtime.state===${JSON.stringify(expected)})`, `${action} state for ${id}`);
    await click('#refresh', 'Refresh');
  };
  await lifecycle(worldA, "pause");
  await waitFor(`document.querySelector('[data-runtime-world=${JSON.stringify(worldA)}]')?.textContent==='paused'`, "first world paused");
  const stateBWhileApaused = await runtimeState(worldB);
  if (stateBWhileApaused === "paused") throw new Error("Pausing one world also paused the other.");
  await lifecycle(worldB, "pause");
  await lifecycle(worldA, "resume");
  await click('[data-view=overview]', "Overview");
  await click('#refresh', "Refresh overview");
  await waitFor("document.querySelectorAll('[data-world-card]').length===3", "overview reconnect");
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-concurrent-worlds.png"), Buffer.from(result.data, "base64")));
  const report = {browser: "Google Chrome headless via DevTools", viewport: "1280x900", mock_inference_only: true,
    worlds: cardStates.map(card => card.id), card_states_before_controls: cardStates,
    checks: ["paired isolated management browser", "three registered world cards", "two separate world workers active concurrently",
      "pause targeted to first world", "second world continued running", "second world paused independently",
      "first world resumed independently", "overview reconnect preserved all cards"],
    screenshot: "watchtower-concurrent-worlds.png"};
  await writeFile(path.join(outputFolder, "browser-report.json"), JSON.stringify(report, null, 2) + "\n");
} finally {
  try { ws?.close(); } catch {}
  browser.kill();
  await new Promise(resolve => { if (browser.exitCode !== null) resolve(); else { browser.once("exit", resolve); setTimeout(resolve, 3000); } });
  await rm(profile, {recursive: true, force: true});
}
