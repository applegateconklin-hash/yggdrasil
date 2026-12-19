import {spawn} from "node:child_process";
import {mkdtemp, readFile, rm, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [origin, output, chrome, configFile] = process.argv.slice(2);
if (!origin || !output || !chrome || !configFile) throw new Error("Expected origin, output, Chrome path and exported configuration.");
const profile = await mkdtemp(path.join(os.tmpdir(), "ygg-test-lab-import-"));
const browser = spawn(chrome, ["--headless=new", "--disable-gpu", "--no-first-run",
  "--disable-background-networking", "--no-proxy-server", "--remote-allow-origins=*",
  "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank"],
  {stdio:"ignore", windowsHide:true});
let ws;
try {
  let port;
  for(let i=0;i<100;i++) {try {port=Number((await readFile(path.join(profile,"DevToolsActivePort"),"utf8")).split(/\s+/)[0]); break;}
    catch {if(browser.exitCode!==null) throw new Error("Chrome exited before debugging started."); await delay(100);}}
  if(!port) throw new Error("Chrome debugging timed out.");
  const pages=await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  ws=new WebSocket(pages.find(x=>x.type==="page").webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve; ws.onerror=reject;});
  let sequence=0; const pending=new Map();
  ws.onmessage=event=>{const value=JSON.parse(event.data); const job=pending.get(value.id);
    if(job){pending.delete(value.id); value.error?job.reject(new Error(value.error.message)):job.resolve(value.result);}};
  const cdp=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const value=await cdp("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true});
    if(value.exceptionDetails) throw new Error(value.exceptionDetails.text); return value.result?.value;};
  const wait=async(expression,name)=>{for(let i=0;i<100;i++){if(await evaluate(expression))return;await delay(100);}
    throw new Error(`Timed out: ${name}: ${await evaluate("document.body.innerText.slice(0,900)")}`);};
  await cdp("Page.enable"); await cdp("Runtime.enable");
  await cdp("Page.navigate",{url:origin});
  await wait("document.body.innerText.includes('Standalone Test Lab connected')", "standalone connection");
  await evaluate("[...document.querySelectorAll('button')].find(x=>x.textContent.includes('New configuration'))?.click()");
  await wait("[...document.querySelectorAll('button')].some(x=>x.textContent.includes('Import configuration JSON'))", "import control");
  const config=JSON.parse(await readFile(configFile,"utf8"));
  await evaluate(`(() => { const input=document.querySelector('input[type=file][accept]');
    const transfer=new DataTransfer(); transfer.items.add(new File([${JSON.stringify(JSON.stringify(config))}],
      'world-profile.json',{type:'application/json'})); input.files=transfer.files;
    input.dispatchEvent(new Event('change',{bubbles:true})); return true; })()`);
  await wait("document.body.innerText.includes('Imported an editable draft')", "editable imported draft");
  await evaluate("document.querySelector('details.advanced-settings > summary')?.click()");
  await wait("document.body.innerText.includes('Journal allowance')", "journal allowance section");
  const controls = await evaluate(`[...document.querySelectorAll('select[name$="journal_mode"]')].map(x=>x.value)`);
  if (JSON.stringify(controls) !== JSON.stringify(["unlimited","limited"])) throw new Error(`Journal modes mismatch: ${JSON.stringify(controls)}`);
  const limit = await evaluate(`document.querySelector('input[name="arm_1_journal_limit"]')?.value`);
  if (limit !== "10") throw new Error(`Journal limit mismatch: ${limit}`);
  await evaluate("[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='Save configuration')?.click()");
  await wait(`[...document.querySelectorAll('.config-list button')].some(x=>x.textContent.includes(${JSON.stringify(config.name)}))`, "saved imported configuration");
  await evaluate("document.querySelector('input[name=\"arm_1_journal_limit\"]')?.scrollIntoView({block:'center'})");
  const screenshot=await cdp("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});
  await writeFile(path.join(output,"test-lab-journal.png"),Buffer.from(screenshot.data,"base64"));
  await evaluate("[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='Start experiment')?.click()");
  await wait("document.body.innerText.includes('Experiment started')", "mock run started from UI");
  await wait("document.body.innerText.includes('Complete') || document.body.innerText.includes('Blocked')", "mock run terminal state");
  const terminalText=await evaluate("document.body.innerText.slice(0,2400)");
  await writeFile(path.join(output,"browser-terminal.txt"),terminalText);
  await writeFile(path.join(output,"browser-report.json"),JSON.stringify({browser:"installed Chrome headless",
    checks:["standalone UI connected","two arm journal modes rendered","ten entry value rendered",
      "configuration JSON imported as draft","draft saved through backend","mock run started from UI",
      "terminal run displayed"]},null,2));
} finally {
  try{ws?.close();}catch{}
  browser.kill(); await new Promise(resolve=>{if(browser.exitCode!==null)resolve();else{browser.once("exit",resolve);setTimeout(resolve,3000);}});
  await rm(profile,{recursive:true,force:true});
}
