const byId = id => document.getElementById(id);
let state, busy = false;
const receiptKey = "yggdrasil-world-control-receipt";
let lastRequest = localStorage.getItem(receiptKey);

async function request(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Yggdrasil-CSRF": state?.csrf || ""},
    body: JSON.stringify(body)
  };
  const response = await fetch("/world-controls/api/" + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The Windows host did not complete that request.");
  return result;
}

function notice(message) {
  byId("notice").textContent = message;
  byId("notice").hidden = !message;
}

function paint() {
  const connected = Boolean(state?.paired);
  byId("operations").hidden = !connected;
  byId("pair").hidden = connected || Boolean(state?.pending);
  const running = state?.status === "running";
  byId("start").disabled = busy || state?.status !== "stopped";
  byId("stop").disabled = busy || !running;
  byId("last-request").hidden = !lastRequest;
  byId("last-request").disabled = busy;
  byId("fresh").querySelector("button").disabled = busy || !running;
  byId("open").hidden = !running;
  byId("connection").textContent = connected
    ? ({running: "World running", stopped: "World stopped", starting: "World is changing state"})[state.status]
    : state?.pending ? "Verify " + state.confirmation + " on the Windows host."
      : "Pair this phone with a Windows world control code.";
}

function clearReceipt() {
  lastRequest = null;
  localStorage.removeItem(receiptKey);
}

async function operate(action, extra = {}) {
  lastRequest = crypto.randomUUID();
  localStorage.setItem(receiptKey, lastRequest);
  await request(action, {world: state.world, instance: state.instance, request_id: lastRequest, ...extra});
  clearReceipt();
}

async function refresh() {
  state = await request("state");
  if (state.approved) {
    await request("activate", {});
    state = await request("state");
  }
  paint();
}

async function run(work) {
  if (busy) return;
  busy = true;
  paint();
  notice("");
  try {
    await work();
    await refresh();
  } catch (error) {
    notice(error.message);
  } finally {
    busy = false;
    paint();
  }
}

byId("pair").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    await request("pair", Object.fromEntries(new FormData(event.currentTarget)));
    // The pending confirmation is shown by the next status response.
    byId("pair").reset();
  });
});
byId("start").addEventListener("click", () => run(() => operate("start")));
byId("stop").addEventListener("click", () => run(() => operate("stop")));
byId("last-request").addEventListener("click", () => run(async () => {
  const result = await request("requests/" + lastRequest);
  if (result.receipt === "completed") {
    clearReceipt();
    notice("The host completed that request. Current world status is shown above.");
  } else if (result.receipt === "unknown") {
    clearReceipt();
    notice("The host has no receipt for that request. Check the current world status before trying again.");
  } else {
    notice("The host accepted the request but has not confirmed completion. Check the current world status.");
  }
}));
byId("fresh").addEventListener("submit", event => {
  event.preventDefault();
  const name = new FormData(event.currentTarget).get("name");
  run(async () => {
    await operate("fresh", {name, confirm: true});
    byId("fresh").reset();
    notice("The separate world is selected. The previous world remains in World Manager.");
  });
});

refresh().catch(() => notice("The Windows control process is unavailable. Check that the PC and Tailscale are running."));
setInterval(() => {
  if (!busy) refresh().catch(() => notice("The Windows control process is unavailable."));
}, 2500);
