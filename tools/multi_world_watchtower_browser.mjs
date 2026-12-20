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
    const page = await evaluate("document.body.innerText.slice(0,1600)");
    const receipt = await evaluate(`(async()=>{try{const k=Object.keys(localStorage).find(k=>k.startsWith('watchtower-management-operation:'));const p=k&&JSON.parse(localStorage.getItem(k));return p?await (await fetch('api/requests/'+p.payload.request_id)).json():null}catch(e){return String(e)}})()`);
    const uiError = await evaluate("document.querySelector('#error')?.textContent");
    throw new Error(`Timed out waiting for ${label}: ${page}; uiError=${uiError}; receipt=${JSON.stringify(receipt)}`);
  };
  const click = async (selector, label) => {
    const ok = await evaluate(`(() => {const b=document.querySelector(${JSON.stringify(selector)}); if(!b||b.disabled)return false;b.click();return true})()`);
    if (!ok) throw new Error(`Cannot click ${label}.`);
  };
  const clickByText = async (text, label) => {
    const outcome = await evaluate(`(() => {const all=[...document.querySelectorAll('button')];const b=all.find(x=>x.textContent.trim()===${JSON.stringify(text)});if(!b)return {found:false,labels:all.map(x=>x.textContent.trim()).slice(-20)};if(b.disabled)return {found:true,disabled:true,labels:all.map(x=>x.textContent.trim()).slice(-20)};b.click();return {found:true,clicked:true}})()`);
    if (!outcome.clicked) throw new Error(`Cannot click ${label}: ${JSON.stringify(outcome)}; content=${String(await evaluate("document.querySelector('#content')?.innerText")).slice(-1500)}`);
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
  const queueCards = await evaluate("[...document.querySelectorAll('[data-world-card]')].filter(card=>card.innerText.includes('Shared inference queue:')).length");
  if (queueCards !== 3) throw new Error(`Per-world cards did not show shared queue status: ${queueCards}`);
  const activeStates = new Set(["running", "waiting", "inference_in_progress"]);
  const activeWorlds = cardStates.filter(card => activeStates.has(card.state)).map(card => card.id);
  if (activeWorlds.length < 2) throw new Error(`Fewer than two disposable worlds reached an active state: ${JSON.stringify(cardStates)}`);
  const worlds = activeWorlds.slice(0, 2);
  const worldClock = async id => evaluate(`fetch('api/overview').then(r=>r.json()).then(o=>o.worlds.find(w=>w.world===${JSON.stringify(id)})?.runtime.world_tick)`);
  await waitFor(`fetch('api/overview').then(r=>r.json()).then(o=>[${JSON.stringify(worlds[0])},${JSON.stringify(worlds[1])}].every(id=>o.worlds.find(w=>w.world===id)?.runtime.world_tick>0.1))`, "independent world clocks to advance");
  await click(`[data-world-card=${JSON.stringify(worlds[0])}] button`, "Observe world");
  await waitFor("document.body.innerText.includes('Effective world runtime configuration')", "effective per-world configuration");
  await click('[data-view=overview]', "Overview");
  await waitFor("document.querySelectorAll('[data-world-card]').length===3", "world cards after configuration review");
  await click('[data-view=administration]', "Administration");
  const selectWorld = async id => {
    await evaluate(`(() => {const s=document.querySelector('#world-select');s.value=${JSON.stringify(id)};s.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
    const label = await evaluate("document.querySelector('#world-select option:checked')?.textContent.split(' · ')[0]");
    await waitFor(`document.querySelector('#content h2')?.textContent===${JSON.stringify(label)}`, `selected world ${label}`);
  };
  const runtimeState = async id => evaluate(`document.querySelector('[data-runtime-world=${JSON.stringify(id)}]')?.textContent`);
  const lifecycle = async (id, action) => {
    await selectWorld(id);
    await waitFor(`document.querySelector('[data-lifecycle-action=${JSON.stringify(action)}]')?.disabled===false`, `${action} enabled for ${id}`);
    await click(`[data-lifecycle-action=${JSON.stringify(action)}]`, action);
    if (["stop", "restart"].includes(action)) {
      await waitFor("document.querySelector('#confirmation')?.open", `${action} confirmation dialog`);
      await click('#confirm-apply', `confirm ${action}`);
    }
    const expected = action === "pause" ? "paused" : ["resume", "restart"].includes(action) ? "active" : action === "stop" ? "stopped" : null;
    if (expected === "active") await waitFor(`fetch('api/overview').then(r=>r.json()).then(o=>["running","waiting","inference_in_progress"].includes(o.worlds.find(w=>w.world===${JSON.stringify(id)})?.runtime.state))`, `${action} state for ${id}`);
    else if (expected) await waitFor(`fetch('api/overview').then(r=>r.json()).then(o=>o.worlds.find(w=>w.world===${JSON.stringify(id)})?.runtime.state===${JSON.stringify(expected)})`, `${action} state for ${id}`);
    await click('#refresh', 'Refresh');
  };
  await lifecycle(worldA, "pause");
  await waitFor(`document.querySelector('[data-runtime-world=${JSON.stringify(worldA)}]')?.textContent==='paused'`, "first world paused");
  const tickAWhilePaused = await worldClock(worldA);
  const tickBBefore = await worldClock(worldB);
  await delay(1200);
  const tickAAfter = await worldClock(worldA);
  const tickBAfter = await worldClock(worldB);
  const stateBWhileApaused = await runtimeState(worldB);
  if (stateBWhileApaused === "paused" || tickBAfter <= tickBBefore || Math.abs(tickAAfter-tickAWhilePaused) > 0.05)
    throw new Error(`Clock independence failed: A ${tickAWhilePaused} -> ${tickAAfter}; B ${tickBBefore} -> ${tickBAfter}; state=${stateBWhileApaused}`);
  await lifecycle(worldB, "pause");
  await lifecycle(worldA, "resume");
  await lifecycle(worldB, "resume");
  const priorWorldB = await evaluate(`fetch('api/overview').then(r=>r.json()).then(o=>o.worlds.find(w=>w.world===${JSON.stringify(worldB)})?.runtime)`);
  await lifecycle(worldB, "restart");
  const restartedWorldB = await waitFor(`fetch('api/overview').then(r=>r.json()).then(o=>{const w=o.worlds.find(w=>w.world===${JSON.stringify(worldB)})?.runtime;return w&&w.instance!==${JSON.stringify(priorWorldB?.instance)}?w:null})`, "second world process restart");
  const survivingWorldA = await evaluate(`fetch('api/overview').then(r=>r.json()).then(o=>o.worlds.find(w=>w.world===${JSON.stringify(worldA)})?.runtime)`);
  if (!restartedWorldB?.pid || restartedWorldB.pid === priorWorldB?.pid) throw new Error("Restart did not replace only the selected worker process.");
  if (!["running", "waiting", "inference_in_progress"].includes(survivingWorldA?.state)) throw new Error("Restarting world B interrupted world A.");
  await click('[data-view=overview]', "Overview");
  await click('#refresh', "Refresh overview");
  await waitFor("document.querySelectorAll('[data-world-card]').length===3", "overview reconnect");
  await click('[data-view=resources]', "Resources");
  await waitFor("document.body.innerText.includes('Host resource governance')", "resource governance workspace");
  await waitFor("document.querySelector('#content form') && document.querySelector('#content details')", "resource metrics and policy controls rendered");
  const resourceStatus = await evaluate("fetch('api/resources').then(r=>{if(!r.ok)throw Error('resource endpoint refused');return r.json()}).then(x=>({sampled_utc:x.sampled_utc,cpu_percent:x.cpu_percent,pressure:x.pressure,admission:x.admission,host_memory:x.host_memory,world_workers:{running_or_reserved:x.world_workers?.running_or_reserved,limit:x.world_workers?.limit,reserved_bytes:x.world_workers?.reserved_bytes,measured_rss_bytes:x.world_workers?.measured_rss_bytes,budget_bytes:x.world_workers?.budget_bytes,items:(x.world_workers?.items||[]).map(w=>({classification:w.classification,state:w.state,reserved_bytes:w.reserved_bytes,measured_rss_bytes:w.measured_rss_bytes,process_identity_available:!!w.pid}))},inference:x.inference?{state:x.inference.state,queued:x.inference.queued,in_flight:x.inference.in_flight,completed:x.inference.completed,cancelled:x.inference.cancelled}:null}))");
  if (!resourceStatus.sampled_utc || !Number.isFinite(resourceStatus.cpu_percent) ||
      !Number.isInteger(resourceStatus.world_workers?.running_or_reserved) ||
      !Number.isInteger(resourceStatus.host_memory?.available_bytes))
    throw new Error(`Resource diagnostics did not return timestamped host and worker measurements: ${JSON.stringify(resourceStatus)}`);
  const classes = resourceStatus.world_workers.items.map(item => item.classification).sort();
  if (resourceStatus.world_workers.running_or_reserved !== 3 ||
      JSON.stringify(classes) !== JSON.stringify(["permanent", "test", "test"]))
    throw new Error(`Three-world resource accounting or authoritative priorities are wrong: ${JSON.stringify(resourceStatus.world_workers)}`);
  const resourceWorkspaceText = await evaluate("document.querySelector('#content')?.innerText.slice(0,1000)");
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-resources-desktop.png"), Buffer.from(result.data, "base64")));
  await click('[data-view=notifications]', "Notifications");
  await waitFor("document.body.innerText.includes('Persistent internal notifications')", "notification center");
  await waitFor("document.querySelectorAll('.notification-group').length===1", "aggregated notifications rendered");
  const notificationAggregation = await evaluate("({groups:[...document.querySelectorAll('.notification-group')].map(x=>({summary:x.querySelector('summary')?.textContent,count:x.querySelectorAll('.record').length})),scopes:[...document.querySelectorAll('.notification-preference legend')].map(x=>x.textContent).filter(x=>x.toLowerCase().includes('new creation'))})");
  if (notificationAggregation.groups.length !== 1 || notificationAggregation.groups[0].count !== 3 ||
      !notificationAggregation.groups[0].summary.includes('Browser Birch') ||
      !notificationAggregation.scopes.some(x=>x.startsWith('World default')) ||
      !notificationAggregation.scopes.some(x=>x.startsWith('Resident ')))
    throw new Error(`Notification aggregation or resident preference scopes are missing: ${JSON.stringify(notificationAggregation)}`);
  await evaluate("document.querySelector('.notification-group').open=true");
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-notifications-desktop.png"), Buffer.from(result.data, "base64")));
  // The default shared world limit is three. Release one disposable test
  // worker after capturing the three-worker resource sample so the mock Test
  // Lab run can reserve the third slot without raising that limit.
  await click('[data-view=administration]', "Administration before Test Lab resource handoff");
  await lifecycle(worldA, "stop");
  await waitFor("fetch('api/resources').then(r=>r.json()).then(x=>x.world_workers?.running_or_reserved===2)",
    "third world reservation released for Test Lab", 20000);
  const releasedResourceStatus = await evaluate("fetch('api/resources').then(r=>r.json()).then(x=>({running_or_reserved:x.world_workers?.running_or_reserved,limit:x.world_workers?.limit,classes:(x.world_workers?.items||[]).map(w=>w.classification).sort()}))");
  await click('[data-view=testlab]', "Test Lab");
  await waitFor("document.body.innerText.includes('WATCHTOWER Test Lab')", "remote Test Lab workspace");
  const testLabDisclosure = await evaluate("document.querySelector('#content')?.innerText.includes('mock inference or an installed local CPU model')");
  if (!testLabDisclosure) throw new Error("Remote Test Lab did not disclose supported mock and CPU execution modes.");
  const configuredCpu = await evaluate("(() => {const selects=[...document.querySelectorAll('#content select')];const execution=selects.find(x=>[...x.options].some(o=>o.value==='cpu'));if(!execution)return false;execution.value='cpu';execution.dispatchEvent(new Event('change',{bubbles:true}));return [...document.querySelectorAll('#content select')].some(x=>[...x.options].some(o=>o.value==='qwen3.8:27b'))})()");
  if (!configuredCpu) throw new Error("Installed CPU model profile was not available in the Test Lab editor.");
  await clickByText("Save configuration", "save CPU inference profile");
  await waitFor("fetch('api/test-lab/configs').then(r=>r.json()).then(o=>o.configs.some(x=>x.device==='cpu'&&x.model==='qwen3.8:27b'))", "saved CPU profile without inference");
  const noCpuRun = await evaluate("fetch('api/test-lab/runs').then(r=>r.json()).then(o=>o.runs.length===0)");
  if (!noCpuRun) throw new Error("Saving a CPU profile unexpectedly created a run.");
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-testlab-desktop.png"), Buffer.from(result.data, "base64")));
  await clickByText("Check readiness", "mock readiness");
  await waitFor("document.body.innerText.includes('Readiness READY')", "mock readiness result");
  await clickByText("Start experiment", "start mock experiment");
  await waitFor("fetch('api/test-lab/runs').then(r=>r.json()).then(o=>o.runs.some(x=>['complete','completed','finished'].includes(String(x.status?.state||'').toLowerCase())))", "mock run completion", 30000);
  await click('[data-view=testlab]', "return Test Lab navigation");
  await waitFor("document.body.innerText.includes('Recorded runs')", "recorded mock run");
  await waitFor("document.querySelector('#content')?.innerText.includes('COMPLETE')", "completed state rendered in Test Lab", 12000);
  const completedRun = await evaluate("fetch('api/test-lab/runs').then(r=>r.json()).then(o=>o.runs.find(x=>['complete','completed','finished'].includes(String(x.status?.state||'').toLowerCase())))");
  if (!completedRun) throw new Error("Completed mock run was not present in Test Lab history.");
  const exported = await evaluate(`fetch('api/test-lab/export?run=${completedRun.id}&artifact=results.json').then(async r=>({ok:r.ok,body:r.ok?await r.text():await r.text()}))`);
  if (!exported.ok || !exported.body.includes("results")) throw new Error(`Mock run JSON export failed: ${JSON.stringify(exported)}`);
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-testlab-complete-desktop.png"), Buffer.from(result.data, "base64")));
  await clickByText("Delete run", "delete eligible completed mock run");
  await waitFor("document.querySelector('#confirmation')?.open", "completed-run deletion confirmation");
  await click('#confirm-apply', "confirm disposable run deletion");
  await waitFor(`fetch('api/test-lab/runs').then(r=>r.json()).then(o=>!o.runs.some(x=>x.id===${JSON.stringify(completedRun.id)}))`, "deleted run removed from history");
  await cdp("Emulation.setDeviceMetricsOverride", {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  await click('[data-view=resources]', "Mobile Resources");
  await waitFor("document.body.innerText.includes('Host resource governance')", "mobile resource workspace");
  const mobileOverflow = await evaluate("({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,body:document.body.scrollWidth})");
  if (mobileOverflow.scroll > mobileOverflow.width + 1) throw new Error(`Mobile management page has horizontal overflow: ${JSON.stringify(mobileOverflow)}`);
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-resources-mobile-390.png"), Buffer.from(result.data, "base64")));
  await cdp("Emulation.setDeviceMetricsOverride", {width: 320, height: 740, deviceScaleFactor: 1, mobile: true});
  const narrowOverflow = await evaluate("({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,body:document.body.scrollWidth})");
  if (narrowOverflow.scroll > narrowOverflow.width + 1) throw new Error(`Narrow mobile management page has horizontal overflow: ${JSON.stringify(narrowOverflow)}`);
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-resources-mobile-320.png"), Buffer.from(result.data, "base64")));
  const mobileViewTests = {};
  const viewReady = {overview:"document.querySelectorAll('[data-world-card]').length===3",
    worlds:"document.querySelector('[data-location-world]')!==null",activity:"document.querySelector('#events')!==null",
    inbox:"document.querySelector('#mail-compose')!==null",notifications:"document.querySelectorAll('.notification-group').length===1",
    resources:"document.querySelector('#content form')!==null",testlab:"[...document.querySelectorAll('#content button')].some(x=>x.textContent.trim()==='Start experiment')",
    administration:"document.querySelectorAll('[data-lifecycle-action]').length===5"};
  for (const [width,height] of [[390,844],[320,740]]) {
    await cdp("Emulation.setDeviceMetricsOverride", {width,height,deviceScaleFactor:1,mobile:true});
    mobileViewTests[`${width}x${height}`]={};
    for (const view of Object.keys(viewReady)) {
      await click(`[data-view=${view}]`, `Mobile ${width}px ${view}`);
      await waitFor(viewReady[view], `mobile ${width}px ${view} view content`, 12000);
      const metrics=await evaluate("({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})");
      mobileViewTests[`${width}x${height}`][view]=metrics;
      if(metrics.scroll>metrics.width+1)throw new Error(`Mobile ${width}px ${view} view has horizontal overflow: ${JSON.stringify(metrics)}`);
    }
  }
  await cdp("Page.captureScreenshot", {format: "png", captureBeyondViewport: false}).then(result =>
    writeFile(path.join(outputFolder, "watchtower-concurrent-worlds.png"), Buffer.from(result.data, "base64")));
  const report = {browser: "Google Chrome headless via DevTools", viewport: "1280x900", mock_inference_only: true,
    worlds: cardStates.map(card => card.id), card_states_before_controls: cardStates,
    checks: ["paired isolated management browser", "three registered world cards", "two separate world workers active concurrently",
      "independent world clocks advanced", "pause froze the selected clock while the other advanced", "second world paused independently",
      "first world resumed independently", "second world restarted with a new process while first continued",
      "per-world inference queue visible", "effective configuration opened for selected world",
      "overview reconnect preserved all cards", "resource governance rendered in authenticated browser",
      "notifications rendered in authenticated browser",
      "three same-world notifications aggregated while individual records remained visible",
      "world-default and resident-specific preferences rendered distinctly", "third disposable world stopped and its reservation released before Test Lab start",
      "remote mock/CPU Test Lab rendered",
      "CPU inference profile was saved without inference", "mock readiness and completion worked through browser UI", "completed run JSON export returned actual result data",
      "eligible disposable mock run was permanently deleted through browser UI",
      "Overview, Worlds, Activity, Inbox, Notifications, Resources, Test Lab, and Administration each rendered with no page-level horizontal overflow at 390px and 320px"],
    resource_workspace_sample: resourceWorkspaceText, resource_measurements: resourceStatus,
    resource_measurements_after_handoff: releasedResourceStatus,
    notification_aggregation: notificationAggregation,
    mobile_viewports: {"390x844":mobileOverflow,"320x740":narrowOverflow}, mobile_view_tests: mobileViewTests,
    mock_run: {id: completedRun.id, state: completedRun.status?.state, accepted: completedRun.status?.completed,
      requested: completedRun.status?.requested, exported_bytes: exported.body.length, deleted_from_history: true},
    screenshots: ["watchtower-concurrent-worlds.png", "watchtower-resources-desktop.png",
      "watchtower-notifications-desktop.png", "watchtower-testlab-desktop.png",
      "watchtower-testlab-complete-desktop.png", "watchtower-resources-mobile-390.png",
      "watchtower-resources-mobile-320.png"],
    screenshot: "watchtower-concurrent-worlds.png"};
  await writeFile(path.join(outputFolder, "browser-report.json"), JSON.stringify(report, null, 2) + "\n");
} finally {
  try { ws?.close(); } catch {}
  browser.kill();
  await new Promise(resolve => { if (browser.exitCode !== null) resolve(); else { browser.once("exit", resolve); setTimeout(resolve, 3000); } });
  await rm(profile, {recursive: true, force: true});
}
