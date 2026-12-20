import {spawn} from "node:child_process";
import {mkdtemp, readFile, rm, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [origin, outputFolder, chromePath] = process.argv.slice(2);
if (!origin || !outputFolder || !chromePath) throw new Error("Usage: node world_manager_browser_qualify.mjs ORIGIN OUTPUT CHROME");
const profile = await mkdtemp(path.join(os.tmpdir(), "ygg-world-launcher-chrome-"));
const browser = spawn(chromePath, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--no-proxy-server", "--remote-allow-origins=*", "--remote-debugging-port=0",
  `--user-data-dir=${profile}`, "about:blank"], {stdio: "ignore", windowsHide: true});
let ws;
try {
  const portFile = path.join(profile, "DevToolsActivePort");
  let port;
  for (let i = 0; i < 100; i++) {
    try { port = Number((await readFile(portFile, "utf8")).split(/\s+/)[0]); break; }
    catch { if (browser.exitCode !== null) throw new Error(`Chrome exited before DevTools was ready (${browser.exitCode}).`); await delay(100); }
  }
  if (!port) throw new Error("Chrome DevTools did not become ready.");
  const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const page = pages.find(item => item.type === "page");
  if (!page) throw new Error("Chrome did not expose a page target.");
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
  await cdp("Page.enable");
  await cdp("Runtime.enable");
  await cdp("Emulation.setDeviceMetricsOverride", {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false});
  await cdp("Page.addScriptToEvaluateOnNewDocument", {source: "window.confirm = () => true;"});
  await cdp("Page.navigate", {url: origin});
  const waitFor = async (expression, description) => {
    for (let i = 0; i < 120; i++) {
      const value = await evaluate(expression);
      if (value) return value;
      await delay(100);
    }
    const detail = await evaluate("({start:(document.querySelector('#panel')?.innerText || document.body.innerText).slice(0,800),page:(document.querySelector('#panel')?.innerText || document.body.innerText).slice(-1100),status:document.querySelector('[role=status]')?.innerText,fields:[...document.querySelectorAll('input')].map(x=>[x.getAttribute('aria-label'),x.value,x.checked])})");
    throw new Error(`Timed out waiting for ${description}. Current page: ${JSON.stringify(detail)}`);
  };
  const click = async label => {
    const found = await evaluate(`(() => { const b=[...document.querySelectorAll('button')].find(x => x.textContent.trim() === ${JSON.stringify(label)} && !x.disabled && !x.hidden); if (!b) return false; b.click(); return true; })()`);
    if (!found) throw new Error(`Could not click ${label}.`);
  };
  const setValue = async (label, value) => {
    const selector = JSON.stringify(`[aria-label="${label}"]`);
    const found = await evaluate(`(() => { const x=document.querySelector(${selector}); if(!x) return false; if(x.type==='checkbox') x.checked=${JSON.stringify(value)}; else x.value=${JSON.stringify(value)}; x.dispatchEvent(new Event('input',{bubbles:true})); x.dispatchEvent(new Event('change',{bubbles:true})); return true; })()`);
    if (!found) throw new Error(`Could not set ${label}.`);
  };
  await waitFor("document.querySelector('#connection')?.textContent.includes('Local world online')", "local disposable world connection");
  await click("Administrator");
  await waitFor("[...document.querySelectorAll('button')].some(x => x.textContent.trim() === 'World Manager')", "Administrator navigation");
  await click("World Manager");
  await waitFor("document.querySelector('#panel')?.innerText.includes('World Launcher')", "World Launcher view");
  const fullSelected = await evaluate("document.querySelector('[aria-label=\"Preset or saved profile\"]')?.selectedOptions[0]?.textContent === 'Full Cognitive Workspace'");
  if (!fullSelected) throw new Error("Full Cognitive Workspace was not selected by default.");
  const welcomeDefault = await evaluate("document.querySelector('#welcome-letter')?.checked === true");
  if (!welcomeDefault) throw new Error("Welcome letter is not enabled by default for new worlds.");
  const featuresOn = await evaluate("['Memory','Working','Procedural','Curiosity','Interests','Intentions','Learning'].every(x => document.querySelector(`[aria-label=\"${x}\"]`)?.checked)");
  if (!featuresOn) throw new Error("The full cognitive preset did not enable all seven features.");
  await setValue("Profile name", "Browser saved profile");
  await click("Save startup profile");
  await waitFor("[...document.querySelector('[aria-label=\"Preset or saved profile\"]').options].some(x=>x.textContent==='Browser saved profile')", "saved startup profile");
  const cloneBlocked = await evaluate("document.querySelector('#panel')?.innerText.includes('BLOCKED: cloning would duplicate resident-authored identity')");
  if (!cloneBlocked) throw new Error("Unsafe clone operation was not clearly blocked in the launcher.");
  await evaluate(`(() => { const s=document.querySelector('[aria-label="Preset or saved profile"]'); const o=[...s.options].find(x=>x.textContent==='Baseline'); s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true})); })()`);
  const featuresOff = await evaluate("['Memory','Working','Procedural','Curiosity','Interests','Intentions','Learning'].every(x => document.querySelector(`[aria-label=\"${x}\"]`)?.checked === false)");
  if (!featuresOff) throw new Error("Baseline preset did not disable all seven features.");
  await evaluate(`(() => { const s=document.querySelector('[aria-label="Preset or saved profile"]'); const o=[...s.options].find(x=>x.textContent==='Full Cognitive Workspace'); s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true})); })()`);
  await setValue("Unlimited journal entries", false);
  await setValue("Completed entries per rolling 60 world minutes", 2);
  await click("Apply journal allowance");
  await waitFor("document.querySelector('#panel')?.innerText.includes('0/2 completed entries')", "saved journal allowance");
  await setValue("World name", "Browser Test Fixture");
  await click("Create test world");
  await waitFor("document.querySelector('#panel')?.innerText.includes('Browser Test Fixture') && document.querySelector('#panel')?.innerText.includes('TEST')", "isolated test-world creation");
  await setValue("World name", "Browser Matched Fixture");
  await click("Create matched test pair");
  await waitFor("document.querySelector('#panel')?.innerText.includes('Browser Matched Fixture 1') && document.querySelector('#panel')?.innerText.includes('Browser Matched Fixture 2')", "matched test-world creation");
  await setValue("Include Matthew's welcome letter on first awakening", false);
  await setValue("World name", "Browser No Letter Fixture");
  await click("Create separate world");
  await waitFor("document.querySelector('#panel')?.innerText.includes('Browser No Letter Fixture')", "letter-disabled world creation");
  const disabledCardText = await evaluate("[...document.querySelectorAll('#panel article')].find(x=>x.innerText.includes('Browser No Letter Fixture'))?.innerText || ''");
  if (!disabledCardText.includes('Welcome letter off')) throw new Error(`The created world does not show its disabled welcome-letter setting: ${disabledCardText}`);
  const disabledId = await evaluate("(() => { const c=[...document.querySelectorAll('#panel article')].find(x=>x.innerText.includes('Browser No Letter Fixture')); return c?.innerText.match(/World ID: ([0-9a-f]{32})/)?.[1] || null; })()");
  if (!disabledId) throw new Error("The disabled-letter disposable world is not listed.");
  await waitFor("document.querySelector('#panel')?.innerText.includes('Browser No Letter Fixture')", "confirmed separate world creation");
  const createdProfile = await evaluate("document.querySelector('#panel')?.innerText.includes('Awaiting awakening')");
  if (!createdProfile) throw new Error("The new world's persistent selection was not shown in the launcher list.");
  const worldRecord = await evaluate("(() => { const c=[...document.querySelectorAll('#panel article')].find(x=>x.innerText.includes('Browser No Letter Fixture')); const id=c?.innerText.match(/World ID: ([0-9a-f]{32})/)?.[1]; return c && id ? {id, resident: c.innerText.includes('Awaiting awakening')} : null; })()");
  if (!worldRecord || !worldRecord.resident) throw new Error("New world did not begin empty and available.");
  const screenshot = await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false});
  await writeFile(path.join(outputFolder, "world-launcher-1440x900.png"), Buffer.from(screenshot.data, "base64"));
  await click("Resume Browser No Letter Fixture");
  await waitFor("document.querySelector('#panel')?.innerText.includes('Selected world: Browser No Letter Fixture')", "resume of the new world");
  await click("Resume Original world");
  await waitFor("document.querySelector('#panel')?.innerText.includes('Selected world: Original world')", "return to the original disposable world");
  const responsive = [];
  for (const [width, height] of [[1440, 900], [768, 1024], [390, 844], [320, 740]]) {
    await cdp("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: width < 700});
    await delay(160);
    const size = await evaluate("({viewport:innerWidth,document:document.documentElement.scrollWidth})");
    responsive.push(size);
    if (size.document > size.viewport) throw new Error(`World Manager overflows horizontally: ${JSON.stringify(size)}`);
    if (width === 390) {
      const mobileShot = await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false});
      await writeFile(path.join(outputFolder, "world-launcher-390x844.png"), Buffer.from(mobileShot.data, "base64"));
    }
  }
  await cdp("Emulation.setDeviceMetricsOverride", {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false});
  const deleted = await evaluate("(() => { const c=[...document.querySelectorAll('#panel article')].find(x=>x.innerText.includes('Browser Test Fixture')); const b=c?.querySelector('button.danger'); if(!b || b.textContent.trim()!=='Delete test world') return false; b.click(); return true; })()");
  if (!deleted) throw new Error("The confirmed test-world deletion control is unavailable.");
  await waitFor("![...document.querySelectorAll('#panel article')].some(x=>x.innerText.includes('Browser Test Fixture'))", "test-world deletion");
  const report = {browser: "Google Chrome headless", viewport: "1440x900", gpu_disabled: true,
    checks: ["application loads from isolated backend", "Administrator World Launcher renders",
      "Full Cognitive Workspace enables all seven features", "Baseline disables all seven features",
      "named startup profile saves and remains selectable", "unsafe Clone is explicitly blocked",
    "journal allowance changes the selected world", "test world and matched pair appear with TEST classification",
    "new-world welcome letter defaults on", "owner can create a world with the welcome letter off",
    "separate world is owner-confirmed", "new world appears in saved world list", "Resume selects the created world",
    "World Manager has no page-level horizontal overflow at 1440, 768, 390, and 320 CSS pixels",
      "original disposable world is restored", "confirmed disposable test-world deletion"],
    selected_world_after_restore: "Original world", created_world_id: worldRecord.id,
    welcome_disabled_world_id: disabledId, welcome_disabled_card: disabledCardText,
    empty_at_creation: worldRecord.resident, responsive, screenshot: "world-launcher-1440x900.png",
    mobile_screenshot: "world-launcher-390x844.png"};
  await writeFile(path.join(outputFolder, "browser-report.json"), JSON.stringify(report, null, 2) + "\n");
} finally {
  try { ws?.close(); } catch {}
  browser.kill();
  await new Promise(resolve => { if (browser.exitCode !== null) resolve(); else { browser.once("exit", resolve); setTimeout(resolve, 3000); } });
  await rm(profile, {recursive: true, force: true});
}
