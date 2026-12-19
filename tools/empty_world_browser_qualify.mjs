import {spawn} from "node:child_process";
import {mkdtemp, readFile, rm, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [origin, output, chrome] = process.argv.slice(2);
if (!origin || !output || !chrome) throw new Error("Expected origin, output and Chrome path.");
const profile = await mkdtemp(path.join(os.tmpdir(), "ygg-empty-lab-browser-"));
const browser = spawn(chrome, ["--headless=new", "--disable-gpu", "--no-first-run",
  "--disable-background-networking", "--no-proxy-server", "--remote-allow-origins=*",
  "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank"],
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
  let sequence = 0; const pending = new Map();
  ws.onmessage = event => { const value = JSON.parse(event.data); if (pending.has(value.id)) {
    const job = pending.get(value.id); pending.delete(value.id);
    value.error ? job.reject(new Error(value.error.message)) : job.resolve(value.result);
  }};
  const cdp = (method, params={}) => new Promise((resolve,reject) => {
    const id=++sequence; pending.set(id,{resolve,reject}); ws.send(JSON.stringify({id,method,params}));
  });
  const evalJS = async expression => {
    const answer = await cdp("Runtime.evaluate", {expression, awaitPromise:true, returnByValue:true});
    if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.text || "Browser evaluation failed.");
    return answer.result?.value;
  };
  const wait = async (expression, label) => { for(let i=0;i<100;i++) {
    if(await evalJS(expression)) return; await delay(100);
  } throw new Error(`Timed out: ${label}. ${await evalJS("document.body.innerText.slice(0,700)")}`); };
  await cdp("Page.enable"); await cdp("Runtime.enable");
  await cdp("Page.navigate", {url:origin});
  await wait("document.querySelector('#state')?.textContent.includes('no worlds registered')", "empty registry screen");
  const initial = await evalJS("document.querySelector('#inventory')?.textContent");
  if (!initial.includes("100 books")) throw new Error("100-book inventory unavailable.");
  await evalJS("document.querySelector('#name').value='Browser first world'");
  await cdp("Page.handleJavaScriptDialog", {accept:true}).catch(()=>{});
  await cdp("Page.addScriptToEvaluateOnNewDocument", {source:"window.confirm=()=>true"});
  await evalJS("window.confirm=()=>true; document.querySelector('#create').click()");
  await wait("document.querySelector('#state')?.textContent.includes('Creating the world') || document.querySelector('title')?.textContent.includes('YGGDRASIL')", "creation request");
  await wait("document.querySelector('#panel') && !document.querySelector('#editor')", "world UI after creation");
  const screenshot = await cdp("Page.captureScreenshot", {format:"png", captureBeyondViewport:false});
  await writeFile(path.join(output,"empty-world-created.png"), Buffer.from(screenshot.data,"base64"));
  await writeFile(path.join(output,"browser-report.json"), JSON.stringify({browser:"installed Chrome headless",
    checks:["empty registry screen", "100-book inventory", "first-world creation via browser", "world UI loaded"]},null,2));
} finally {
  try {ws?.close();} catch {}
  browser.kill();
  await new Promise(resolve=>{if(browser.exitCode!==null) resolve(); else {browser.once("exit",resolve);setTimeout(resolve,3000);}});
  await rm(profile,{recursive:true,force:true});
}
