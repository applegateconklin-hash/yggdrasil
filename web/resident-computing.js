const $ = id => document.getElementById(id);
let token = null, csrf = null, sessionMode = null;
let selectedWorld = null, projectRecord = null, playerSession = null, executionId = null;
let outputCursor = 0, pollTimer = null, busy = false;

function notice(message) { $("notice").textContent = message; }
async function jsonRequest(path, method = "GET", body = undefined) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (csrf) headers["X-Yggdrasil-CSRF"] = csrf;
  const options = {method, headers, credentials: "same-origin"};
  if (body !== undefined) { headers["Content-Type"] = "application/json"; options.body = JSON.stringify(body); }
  const response = await fetch(path, options);
  const value = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(value.error || `Request failed (${response.status})`);
  return value;
}

async function openOwnerSession() {
  const client = await jsonRequest("/api/client");
  if (client.transport === "private") {
    if (!client.paired || !client.modes?.includes("admin")) throw new Error("Pair this device and grant it Administrator access first.");
    csrf = client.csrf;
  }
  const opened = await jsonRequest("/api/session", "POST", {mode: "admin"});
  token = opened.token || null;
  csrf = opened.csrf || csrf;
  sessionMode = opened.mode;
  if (sessionMode !== "admin") throw new Error("An Administrator session is required.");
}

function options(select, items, label) {
  const prior = select.value;
  select.replaceChildren();
  for (const item of items) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = label(item);
    select.append(option);
  }
  if (items.some(item => item.id === prior)) select.value = prior;
}

const selected = select => select.value || null;
const action = (operation, arguments_ = {}) => jsonRequest("/api/admin/resident-computing/action", "POST",
  {world: selectedWorld, operation, arguments: arguments_});

async function refreshWorlds() {
  const data = await jsonRequest("/api/admin/resident-computing/worlds");
  options($("world"), data.worlds.map(world => ({id: world.world_id, ...world})),
    world => `${world.world_id} · ${world.runtime_state}${world.execution_enabled ? " · Python lab enabled" : " · execution disabled"}`);
  selectedWorld = selected($("world"));
  if (!selectedWorld) {
    $("project").replaceChildren(); $("facts").textContent = "No running Ginnungagap computer is available.";
    notice("Project inspection is available for running Ginnungagap worlds.");
    return;
  }
  await refreshProjects();
}

async function refreshProjects() {
  selectedWorld = selected($("world"));
  if (!selectedWorld) return;
  const data = await jsonRequest(`/api/admin/resident-computing/projects?world=${encodeURIComponent(selectedWorld)}`);
  options($("project"), data.projects.map(item => ({id: item.id, ...item})), item => `${item.name} · ${item.status || "saved"}`);
  await loadProject();
}

async function loadProject() {
  selectedWorld = selected($("world"));
  const projectId = selected($("project"));
  if (!selectedWorld || !projectId) {
    projectRecord = null; $("facts").textContent = "No saved project in this world.";
    options($("source-file"), [], item => item.path); options($("revision"), [], item => item.label);
    return;
  }
  const data = await jsonRequest(`/api/admin/resident-computing/project?world=${encodeURIComponent(selectedWorld)}&project=${encodeURIComponent(projectId)}`);
  projectRecord = data.project;
  $("facts").textContent = JSON.stringify(projectRecord, null, 2);
  const files = projectRecord.files || [];
  options($("source-file"), files.map(file => ({id: file.path, ...file})), file => `${file.path} · ${file.size} bytes`);
  const revisions = projectRecord.revisions || [];
  options($("revision"), revisions.map(revision => ({id: revision.id, ...revision})), revision => `${revision.label || "Revision"} · ${revision.id.slice(0, 8)}`);
  await refreshGames();
}

async function readSource() {
  const range = $("source-lines").value.trim().match(/^(\d+)-(\d+)$/);
  if (!range) throw new Error("Enter a line range such as 1-40.");
  const params = new URLSearchParams({world: selectedWorld, project: selected($("project")),
    path: selected($("source-file")), start: range[1], end: range[2]});
  const data = await jsonRequest(`/api/admin/resident-computing/source?${params}`);
  $("source").textContent = data.excerpt.text || JSON.stringify(data.excerpt, null, 2);
}

async function refreshGames() {
  if (!selectedWorld) return;
  const data = await action("games");
  const games = data.result?.games || [];
  options($("game"), games.map(game => ({id: `${game.project_id}:${game.revision_id}`, ...game})),
    game => `${game.name} · ${game.revision_id.slice(0, 8)}`);
}

function setPlayerControls(active) {
  $("run-game").disabled = !active || !executionId || busy;
  $("end-game").disabled = !active || busy;
  $("game-input").querySelector("button").disabled = !active || !executionId || busy;
  $("save-game").disabled = !active || busy;
  $("resume-game").disabled = !active || busy;
}

function appendOutput(events) {
  const consoleBox = $("console");
  for (const event of events || []) {
    if (event.stream !== "stdout") continue;
    consoleBox.textContent += event.text;
  }
  consoleBox.scrollTop = consoleBox.scrollHeight;
}

async function refreshPlayer() {
  if (!playerSession || !executionId || busy) return;
  const [status, output] = await Promise.all([
    action("status", {session_id: playerSession, execution_id: executionId}),
    action("output", {session_id: playerSession, execution_id: executionId, after: outputCursor, budget: 2048}),
  ]);
  appendOutput(output.result?.events);
  outputCursor = output.result?.next || outputCursor;
  const state = status.result?.state;
  notice(state ? `Owner game state: ${state}` : "Owner game is running.");
  $("save-game").disabled = state !== "completed";
  if (["completed", "runtime_error", "failed", "cancelled", "execution_timeout", "memory_limit", "output_limit"].includes(state)) {
    $("run-game").disabled = true;
    $("game-input").querySelector("button").disabled = true;
    return;
  }
  if (state === "waiting_for_input") {
    $("game-input").querySelector("button").disabled = false;
  } else {
    pollTimer = setTimeout(() => refreshPlayer().catch(error => notice(error.message)), 400);
  }
}

async function runPlayer() {
  if (!playerSession || busy) return;
  busy = true; setPlayerControls(true);
  try {
    const result = await action("run", {session_id: playerSession, entry: "main.py"});
    executionId = result.result?.result?.execution_id || result.result?.execution_id;
    outputCursor = 0;
    $("run-game").disabled = true;
  } finally { busy = false; setPlayerControls(true); }
  await refreshPlayer();
}

async function startPlayer() {
  const value = selected($("game"));
  if (!value) throw new Error("Choose a published game revision.");
  const [projectId, revisionId] = value.split(":");
  const result = await action("start", {project_id: projectId, revision_id: revisionId});
  playerSession = result.result.session_id;
  executionId = null; outputCursor = 0;
  $("console").textContent = "";
  setPlayerControls(true);
  await runPlayer();
}

async function publishRevision() {
  const projectId = selected($("project")), revisionId = selected($("revision"));
  if (!projectId || !revisionId) throw new Error("Choose a saved project revision first.");
  await action("publish", {project_id: projectId, revision_id: revisionId});
  await refreshGames();
  notice("The selected immutable revision is published for owner play.");
}

function bind(id, callback) {
  $(id).addEventListener("click", () => Promise.resolve(callback()).catch(error => notice(error.message)));
}

async function initialize() {
  await openOwnerSession();
  notice("Administrator session verified. Resident project data stays in its world environment.");
  await refreshWorlds();
}

bind("refresh", refreshWorlds);
bind("read-source", readSource);
bind("publish", publishRevision);
bind("refresh-games", refreshGames);
bind("start-game", startPlayer);
bind("run-game", runPlayer);
bind("end-game", async () => {
  if (pollTimer) clearTimeout(pollTimer);
  await action("end", {session_id: playerSession});
  playerSession = executionId = null; setPlayerControls(false); notice("Owner game session ended.");
});
bind("save-game", async () => {
  const result = await action("save", {session_id: playerSession, execution_id: executionId, path: $("save-path").value});
  notice(result.result?.saved ? `Saved player progress to ${result.result.path}.` : "Save did not complete.");
});
bind("resume-game", async () => {
  const result = await action("resume", {session_id: playerSession, entry: "main.py", state_path: $("load-path").value});
  executionId = result.result?.result?.execution_id || result.result?.execution_id;
  outputCursor = 0; await refreshPlayer();
});
$("world").addEventListener("change", () => refreshProjects().catch(error => notice(error.message)));
$("project").addEventListener("change", () => loadProject().catch(error => notice(error.message)));
$("game-input").addEventListener("submit", async event => {
  event.preventDefault();
  if (!playerSession || !executionId) return;
  try {
    await action("input", {session_id: playerSession, execution_id: executionId, text: $("input-text").value});
    $("input-text").value = "";
    $("game-input").querySelector("button").disabled = true;
    pollTimer = setTimeout(() => refreshPlayer().catch(error => notice(error.message)), 100);
  } catch (error) { notice(error.message); }
});
initialize().catch(error => notice(error.message));
