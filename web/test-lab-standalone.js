import {createTestLab} from "/test-lab.js";

const message = document.querySelector("#message");
const connection = document.querySelector("#connection");
let token;
function report(value) {
  message.textContent = value;
  message.hidden = !value;
}
async function api(path, data, retry = true, download = false) {
  if (!token) {
    const response = await fetch("/api/session", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({mode: "admin"})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error ?? "Could not open local Test Lab session.");
    token = result.token;
  }
  const options = {headers: {Authorization: `Bearer ${token}`}};
  if (data !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  // The shared component already prefixes Test Lab calls with `test-lab/`.
  // Standalone-only controls (cleanup/shutdown) are explicitly namespaced too.
  const response = await fetch(`/api/${path}`, options);
  const result = response.ok && download ? await response.blob() : await response.json();
  if (response.status === 401 && retry) { token = undefined; return api(path, data, false, download); }
  if (!response.ok) throw new Error(result.error ?? "Test Lab request failed.");
  return result;
}

const ready = await fetch("/api/test-lab/ready");
const identity = ready.ok ? await ready.json() : {};
if (!ready.ok || identity.mode !== "standalone-test-lab") {
  connection.textContent = "This is not the standalone Test Lab service.";
  throw new Error("Standalone Test Lab identity check failed.");
}
if (identity.api_version !== 3) {
  connection.textContent = "Test Lab backend update required";
  report("The Test Lab backend is older than this interface. Stop it after its worker finishes, then reopen the launcher.");
  document.querySelector("#shutdown").addEventListener("click", async () => {
    if (!confirm("Stop the older Test Lab backend? Active experiments must finish or be cancelled first.")) return;
    try { await api("test-lab/shutdown", {}); connection.textContent = "Backend stopping. Reopen the launcher."; }
    catch (error) { report(error.message); }
  });
  throw new Error("Test Lab backend version mismatch.");
}
connection.textContent = "Standalone Test Lab connected · localhost";
const lab = createTestLab({api, report});
document.querySelector("#lab").append(lab.root);
try { await lab.renew(); }
catch (error) { report(error.message); }
document.querySelector("#cleanup").addEventListener("click", async event => {
  if (!confirm("Permanently delete every stopped experiment that is not needed as another run’s saved fixture? This removes its worlds, traces, exports, receipts and history.")) return;
  event.currentTarget.disabled = true;
  try {
    const result = await api("test-lab/runs/cleanup", {});
    await lab.renew();
    report(`Deleted ${result.deleted.length} run(s); retained ${result.retained.length}.` +
      (result.retained.length ? ` First retained item: ${result.retained[0].reason}` : ""));
  } catch (error) { report(error.message); }
  finally { event.currentTarget.disabled = false; }
});
document.querySelector("#shutdown").addEventListener("click", async event => {
  if (!confirm("Stop the standalone Test Lab backend? The browser window will disconnect. Active experiments must be cancelled and sealed first.")) return;
  event.currentTarget.disabled = true;
  try {
    await api("test-lab/shutdown", {});
    connection.textContent = "Test Lab backend stopping. Reopen the launcher to reconnect.";
  } catch (error) { report(error.message); event.currentTarget.disabled = false; }
});
