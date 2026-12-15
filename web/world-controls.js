const byId = id => document.getElementById(id);
let state, busy = false;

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
  byId("fresh").querySelector("button").disabled = busy || !running;
  byId("open").hidden = !running;
  byId("connection").textContent = connected
    ? ({running: "World running", stopped: "World stopped", starting: "World is changing state"})[state.status]
    : state?.pending ? "Verify " + state.confirmation + " on the Windows host."
      : "Pair this phone with a Windows world control code.";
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
byId("start").addEventListener("click", () => run(() => request("start", {world: state.world})));
byId("stop").addEventListener("click", () => run(() => request("stop", {world: state.world})));
byId("fresh").addEventListener("submit", event => {
  event.preventDefault();
  const name = new FormData(event.currentTarget).get("name");
  run(async () => {
    await request("fresh", {world: state.world, name, confirm: true});
    byId("fresh").reset();
    notice("The separate world is selected. The previous world remains in World Manager.");
  });
});

refresh().catch(() => notice("The Windows control process is unavailable. Check that the PC and Tailscale are running."));
setInterval(() => {
  if (!busy) refresh().catch(() => notice("The Windows control process is unavailable."));
}, 2500);
