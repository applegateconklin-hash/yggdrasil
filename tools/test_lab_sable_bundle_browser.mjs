import {spawn} from "node:child_process";
import {readFile, writeFile} from "node:fs/promises";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [origin, output, chrome, summaryPath, requestsPath] = process.argv.slice(2);
if (![origin, output, chrome, summaryPath, requestsPath].every(Boolean))
  throw new Error("Expected origin, output directory, Chrome path, and the two sealed bundle files.");
const profile = path.join(output, "chrome-profile");
const browser = spawn(chrome, ["--headless=new", "--disable-gpu", "--no-first-run",
  "--disable-background-networking", "--no-proxy-server", "--remote-allow-origins=*",
  "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank"],
  {stdio:"ignore", windowsHide:true});
let ws;
try {
  let port;
  for (let i=0; i<100; i++) {
    try { port=Number((await readFile(path.join(profile,"DevToolsActivePort"),"utf8")).split(/\s+/)[0]); break; }
    catch { if (browser.exitCode!==null) throw new Error("Chrome exited before debugging started."); await delay(100); }
  }
  if (!port) throw new Error("Chrome debugging timed out.");
  const pages=await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  ws=new WebSocket(pages.find(x=>x.type==="page").webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve; ws.onerror=reject;});
  let sequence=0; const pending=new Map();
  ws.onmessage=event=>{const value=JSON.parse(event.data); const job=pending.get(value.id);
    if(job){pending.delete(value.id); value.error?job.reject(new Error(value.error.message)):job.resolve(value.result);}
    if(value.method==="Page.javascriptDialogOpening")
      ws.send(JSON.stringify({id:++sequence,method:"Page.handleJavaScriptDialog",params:{accept:true}}));
  };
  const cdp=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const value=await cdp("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true});
    if(value.exceptionDetails) throw new Error(value.exceptionDetails.text); return value.result?.value;};
  const wait=async(expression,name)=>{for(let i=0;i<150;i++){if(await evaluate(expression))return;await delay(100);}
    throw new Error(`Timed out: ${name}: ${(await evaluate("document.body.innerText")).slice(0,1200)}`);};
  await cdp("Page.enable"); await cdp("Runtime.enable"); await cdp("DOM.enable");
  await cdp("Emulation.setDeviceMetricsOverride",{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await cdp("Page.navigate",{url:origin});
  await wait("document.body.innerText.includes('Standalone Test Lab connected')", "standalone Test Lab connection");
  await evaluate(`[...document.querySelectorAll('button')].find(x=>x.textContent.includes('New configuration'))?.click()`);
  await wait("[...document.querySelectorAll('button')].some(x=>x.textContent.includes('Import sealed Sable bundle'))", "sealed import control");
  await evaluate(`[...document.querySelectorAll('button')].find(x=>x.textContent.includes('Import sealed Sable bundle'))?.click()`);
  const doc=await cdp("DOM.getDocument");
  const input=await cdp("DOM.querySelector",{nodeId:doc.root.nodeId,selector:"input[type=file][multiple]"});
  if(!input.nodeId) throw new Error("Sealed bundle file input was not rendered.");
  await cdp("DOM.setFileInputFiles",{nodeId:input.nodeId,files:[summaryPath,requestsPath]});
  await wait("document.body.innerText.includes('Verified and imported 48 matched pairs')", "verified sealed bundle import");
  await wait("document.body.innerText.includes('Sable neutral action order')", "sealed comparison draft");
  await evaluate(`(() => {const summary=[...document.querySelectorAll('summary')].find(x=>x.querySelector('strong')?.textContent.trim()==='Advanced');
    if(summary && !summary.parentElement.open) summary.click(); return true;})()`);
  const unreserved=await evaluate(`(() => {const field=document.querySelector('[name="sable_window_end"]');
    return Boolean(field) && field.value==='' && document.body.innerText.includes('This cutoff is not a GPU reservation or owner authorization.');})()`);
  if(!unreserved) throw new Error("Bundle import prefilled or mislabelled owner GPU authorization.");
  await evaluate(`(() => {const field=document.querySelector('[name="sable_window_end"]');
    const end=new Date(Date.now()+30*60*1000); field.value=new Date(end.getTime()-end.getTimezoneOffset()*60000).toISOString().slice(0,16);
    field.dispatchEvent(new Event('input',{bubbles:true})); field.dispatchEvent(new Event('change',{bubbles:true})); return true;})()`);
  await evaluate(`[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='Save configuration')?.click()`);
  await wait("document.body.innerText.includes('Configuration saved.')", "saved Sable configuration");
  const evidence=await evaluate(`(async()=>{
    const sessionResponse=await fetch('/api/session',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({mode:'admin'})});
    const session=await sessionResponse.json();
    const response=await fetch('/api/test-lab/configs',{headers:{Authorization:'Bearer '+session.token}});
    const value=await response.json();
    const item=(value.configs||[]).find(x=>x.name==='Sable neutral action order · 96 requests');
    return {session_ok:sessionResponse.ok,configs_ok:response.ok,config_name:item?.name,
      bundle_id:item?.sable_bundle_id,api_version:(await (await fetch('/api/test-lab/ready')).json()).api_version};
  })()`);
  if(!evidence.session_ok || !evidence.configs_ok || !evidence.bundle_id || evidence.api_version!==4)
    throw new Error(`Saved config verification failed: ${JSON.stringify(evidence)}`);
  const controls=await evaluate(`(() => {
    const summary=[...document.querySelectorAll('summary')].find(x=>x.querySelector('strong')?.textContent.trim()==='Advanced');
    if(summary && !summary.parentElement.open) summary.click();
    document.querySelector('.feature-section')?.scrollIntoView({block:'start'});
    const featureControls=[...document.querySelectorAll('.feature-section input, .feature-section button')];
    const windowEnd=document.querySelector('[name="sable_window_end"]');
    const lockedNames=['model','device','decisions','arm_count','context','tokens','temperature','thinking'];
    return {feature_controls_unavailable:featureControls.length===0,
      sealed_explanation:document.body.innerText.includes('does not instantiate a world, apply cognition switches, execute actions, or advance simulated time.'),
      captured_profile_locked:lockedNames.every(name=>document.querySelector('[name="'+name+'"]')?.disabled),
      window_end_editable:Boolean(windowEnd) && !windowEnd.disabled};
  })()`);
  if(!controls.feature_controls_unavailable || !controls.sealed_explanation ||
      !controls.captured_profile_locked || !controls.window_end_editable)
    throw new Error(`Sealed settings were not presented as read-only: ${JSON.stringify(controls)}`);
  const screenshot=await cdp("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});
  await writeFile(path.join(output,"sable-import-configure.png"),Buffer.from(screenshot.data,"base64"));
  await writeFile(path.join(output,"browser-report.json"),JSON.stringify({browser:"installed Chrome headless",
    checks:["standalone Test Lab connected without world UI","exact sealed bundle imported and hash verified",
      "editable 2 × 48 configuration saved and read back","sealed feature controls are absent; captured profile is locked; planned stop cutoff remains editable",
      "import did not imply an owner reservation; a test-only cutoff was entered",
      "no readiness check or inference requested"],...evidence,...controls,imported_cutoff_empty:unreserved},null,2));
} finally {
  try{ws?.close();}catch{}
  browser.kill(); await new Promise(resolve=>{if(browser.exitCode!==null)resolve();else{browser.once("exit",resolve);setTimeout(resolve,3000);}});
}
