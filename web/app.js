import {archiveReading} from "/archive-reader.js";
import {worldRenderer} from "/world.js";

const $ = id => document.getElementById(id);
const icons = {moving: "›", reading: "▤", researching: "⌕", writing: "✎", resting: "☾",
  conversing: "❞", creating: "✦", reflecting: "◇", idle: "·", exploring: "◉"};
const modes = {
  observer: [["resident", "Identity"], ["research", "Internet Archive"], ["events", "Events"], ["creations", "Creations"], ["object", "Inspect"]],
  visitor: [["talk", "Conversation"], ["object", "Interact"], ["creations", "Shared"]],
  admin: [["admin", "Controls"], ["events", "History"], ["creations", "Creations"]],
};
const directions = {arrowup: [0, -1], w: [0, -1], arrowdown: [0, 1], s: [0, 1],
  arrowleft: [-1, 0], a: [-1, 0], arrowright: [1, 0], d: [1, 0]};
let world, simulation, renderer, mode = "observer", tab = "resident", following = false;
let selection, inventory, objectResult, toastTimer, signature, archivedEvents = [], olderCreations = [];
let moreCreations = true;
let talkingDraft = "", keys = new Set(), pad = null, moveInFlight = false, changedVisitor = 0;
let lastMessageCount = 0, stopped = false;
let researchReport, researchPending, archiveSession;

function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
}
function append(parent, ...children) {
  parent.append(...children);
  return parent;
}
function button(label, work, className = "", disabled = false) {
  const element = node("button", label, className);
  element.type = "button";
  element.disabled = disabled;
  element.addEventListener("click", () => run(work, element));
  return element;
}
function title(label) { return node("h3", label); }
function muted(value) { return node("p", value, "muted"); }
function render(...children) { $("panel").replaceChildren(...children); }
function list(items, draw, empty) {
  if (!items.length) return muted(empty);
  return append(node("ul", undefined, "list"), ...items.map(draw));
}
function group(...children) { return append(node("div", undefined, "actions"), ...children); }
function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 3700);
}
async function run(work, control) {
  if (!work) return;
  if (control) control.disabled = true;
  try { await work(); }
  catch (error) { toast(error.message); }
  finally { if (control) control.disabled = false; }
}
async function api(path, data) {
  const options = data === undefined ? {} :
    {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)};
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error ?? "Local request failed.");
  return result;
}
async function post(path, data = {}) {
  const result = await api(path, data);
  await refresh();
  return result;
}
function openReading(type, name, body, source) {
  $("reading-type").textContent = type;
  $("reading-title").textContent = name;
  $("reading-body").textContent = body;
  $("reading-source").textContent = source;
  $("reader").showModal();
}
function changeTab(next) {
  if (tab !== next) {
    archivedEvents = [];
    olderCreations = [];
    moreCreations = true;
    signature = undefined;
    $("panel").scrollTop = 0;
  }
  tab = next;
  for (const item of $("tabs").children) {
    if (item.dataset.tab === tab) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  paintPanel();
  if (next === "research" || next === "admin") run(loadResearch);
}
function changeMode(next) {
  mode = next;
  keys.clear(); pad = null;
  document.querySelectorAll("[data-mode]").forEach(control => {
    if (control.dataset.mode === mode) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  });
  $("tabs").replaceChildren(...modes[mode].map(([key, name]) => {
    const control = button(name, () => changeTab(key));
    control.dataset.tab = key;
    return control;
  }));
  signature = undefined;
  olderCreations = [];
  moreCreations = true;
  changeTab(modes[mode][0][0]);
  paintPresence();
  if (mode === "admin") run(loadModels);
}
function mapSelect(type, key) {
  selection = {type, key};
  objectResult = undefined;
  renderer.select(key);
  const interactMode = mode === "admin" ? "observer" : mode;
  if (interactMode !== mode) changeMode(interactMode);
  signature = undefined;
  changeTab("object");
}
function findVisitorPlace(visitor) {
  if (!visitor?.active) return undefined;
  return Object.entries(world.places).find(([, place]) => {
    const [l, t, r, b] = place.bounds;
    return visitor.x >= l && visitor.x <= r && visitor.y >= t && visitor.y <= b;
  })?.[0];
}
function paintPresence() {
  if (!simulation || !world) return;
  const {status, identity, activity, visitor, tick} = simulation;
  const moving = activity.kind === "moving" && tick < activity.until;
  const place = world.places[moving ? activity.origin : simulation.place].name;
  const alert = status.phase === "unavailable" || status.phase === "error";
  $("resident-name").textContent = identity?.name ?? "Awaiting awakening";
  $("monogram").textContent = identity ? [...identity.name][0].toLocaleUpperCase() : "✧";
  $("location").textContent = place;
  $("activity").textContent = activity.kind === "moving" && !moving ?
    "Arrived at " + world.places[simulation.place].name : activity.label;
  $("phase").textContent = status.stopping ? "Stopping" : status.busy ? "Thinking · local inference" :
    status.paused ? "Autonomy paused" : status.phase === "unavailable" ? "Model unavailable" :
    status.phase === "error" ? "Decision held for retry" : "Autonomy running";
  $("activity-icon").textContent = status.busy ? "…" : status.paused ? "Ⅱ" :
    alert ? "!" : (icons[activity.kind] ?? "◇");
  $("diagnostic").hidden = !status.error;
  $("diagnostic").textContent = status.error ?? "";
  const minutes = 480 + Math.floor(tick / 3);
  const pad = number => String(number).padStart(2, "0");
  $("clock").textContent = "Day " + pad(1 + Math.floor(minutes / 1440)) + " · " +
    pad(Math.floor(minutes / 60) % 24) + ":" + pad(minutes % 60);
  $("dpad").hidden = mode !== "visitor" || !visitor.active;
  $("map-hint").textContent = mode === "visitor" && visitor.active ?
    "Walk with WASD, arrows or the pad" : "Select a place or object to inspect";
}

function paintPanel() {
  if (!simulation || !world) return;
  const {identity, creations, messages, events, config, status, backups, visitor, can_talk: close} = simulation;
  const relevant = {
    resident: () => [identity, simulation.relationship, events.filter(e => e.origin === "inhabitant").slice(0, 3)],
    events: () => [events, archivedEvents],
    research: () => researchReport,
    creations: () => [creations, olderCreations, moreCreations],
    talk: () => [messages, visitor.active, findVisitorPlace(visitor), close, identity?.name, status.paused],
    object: () => [selection, objectResult, findVisitorPlace(visitor)],
    admin: () => [config, status.paused, status.busy, status.step_pending, status.error, backups, inventory, researchReport?.enabled, researchReport?.archive_only],
  }[tab]();
  const next = JSON.stringify([mode, tab, relevant]);
  if (signature === next) return;
  signature = next;
  ({
    resident: showResident, events: showEvents, creations: showCreations, talk: showTalk,
    research: () => render(archiveReading(researchReport)), object: showObject, admin: showAdmin,
  })[tab]();
}
function showResident() {
  const {identity, relationship, events} = simulation;
  if (!identity) {
    render(title("Identity"), muted("The inhabitant can choose a name and a self-description in its first decision."));
    return;
  }
  const parts = [title("Self-description"), node("p", identity.description), title("Interests")];
  if (identity.interest.length) {
    parts.push(append(node("div", undefined, "tag-list"), ...identity.interest.map(item => {
      const tag = node("span", item.title, "tag");
      tag.title = item.body + " · Event " + item.evidence;
      return tag;
    })));
  } else parts.push(muted("No interests recorded yet."));
  for (const [key, heading] of [["preference", "Preferences"], ["goal", "Goals"], ["project", "Projects"],
    ["relationship", "Relationship notes"]]) {
    if (identity[key].length) {
      parts.push(title(heading), list(identity[key], item =>
        append(node("li", undefined, "item"), node("p", item.title + " · " + item.body),
          node("small", "Evidence · event " + item.evidence)), ""));
    }
  }
  if (relationship.encounters) parts.push(muted(
    relationship.encounters + " visits from Rigr · " + relationship.exchanges + " inhabitant messages"));
  parts.push(title("Recent activity"), eventList(events.filter(e => e.origin === "inhabitant").slice(0, 3)));
  render(...parts);
}
function eventList(events) {
  return list(events, event => append(node("li", undefined, "event"), node("p", event.summary),
    node("small", String(event.id) + " · " + event.origin.toUpperCase() + " · " +
      new Date(event.utc).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}),
    event.origin === "admin" ? "admin" : "")), "No events recorded.");
}
function showEvents() {
  const events = [...new Map([...simulation.events, ...archivedEvents].map(e => [e.id, e])).values()]
    .sort((a, b) => b.id - a.id);
  const children = [title("World events"), eventList(events)];
  if (events.at(-1)?.id > 1) {
    children.push(button("Load older events", async () => {
      archivedEvents = [...archivedEvents, ...await api("events?before=" + events.at(-1).id)];
      paintPanel();
    }));
  }
  render(...children);
}
function creationItem(item) {
  return append(node("li", undefined, "item"), button(item.title, async () => {
    const record = await api("creations/" + encodeURIComponent(item.id) + (mode === "visitor" ? "?view=visitor" : ""));
    openReading(record.kind === "reflect" ? "JOURNAL" : record.kind === "craft" ? "OBJECT" : "DOCUMENT",
      record.title, record.body, record.folder + " · Event " + record.updated_event);
  }, "linklike"), node("small", item.folder + " · " +
    (item.kind === "reflect" ? "Journal" : item.kind === "craft" ? "Object" : "Document") +
    (item.shared ? " · Shared" : "")));
}
function showCreations() {
  const records = [...new Map([...olderCreations, ...simulation.creations]
    .map(item => [item.id, item])).values()].filter(item => mode !== "visitor" || item.shared)
    .sort((a, b) => b.updated_event - a.updated_event);
  const children = [title(mode === "visitor" ? "Shared creations" : "Resident creations"),
    list(records, creationItem, "There are no creations in this view yet.")];
  if (moreCreations && simulation.creations.length === 48) {
    children.push(button("Load older creations", async () => {
      const cursor = olderCreations.at(-1) ?? simulation.creations.at(-1);
      const view = mode === "visitor" ? "&view=visitor" : "";
      const page = await api("creations?before=" + cursor.updated_event + view);
      olderCreations.push(...page);
      moreCreations = page.length === 48;
      paintPanel();
    }));
  }
  render(...children);
}
function showTalk() {
  const {visitor, messages, identity, status, can_talk: close} = simulation;
  const parts = [];
  if (!visitor.active) {
    parts.push(title("Visit Birch Crossing"), muted("Enter at the South Gate and approach the inhabitant to speak."),
      button("Enter as Rigr", () => post("visitor/enter"), "primary"));
  } else {
    const place = world.places[findVisitorPlace(visitor)]?.name ?? "Connecting paths";
    parts.push(title(place), group(button("Leave world", () => post("visitor/leave"))));
    parts.push(muted(close ? (status.paused ? "Nearby. The inhabitant is paused." : "You are within speaking distance.") :
      "Use the arrow keys, WASD or the movement pad to approach the inhabitant."));
  }
  const transcript = append(node("div", undefined, "transcript"), ...messages.map(message =>
    append(node("div", undefined, "bubble " + message.speaker),
      node("b", message.speaker === "visitor" ? "Rigr" + (message.pending ? " · awaiting reply" : "") : (identity?.name ?? "Inhabitant")),
      node("p", message.body))));
  transcript.setAttribute("aria-label", "Conversation history");
  if (messages.length) parts.push(transcript);
  const form = node("form", undefined, "fields");
  const input = node("textarea");
  input.id = "message"; input.maxLength = 600; input.required = true;
  input.placeholder = "Speak to " + (identity?.name ?? "the inhabitant");
  input.value = talkingDraft; input.disabled = !close;
  input.addEventListener("input", () => { talkingDraft = input.value; });
  const submit = node("button", "Send", "primary");
  submit.type = "submit"; submit.disabled = !close;
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!input.value.trim()) return;
    run(async () => {
      await api("visitor/say", {body: input.value});
      talkingDraft = ""; input.value = "";
      await refresh();
    }, submit);
  });
  if (visitor.active) parts.push(append(form, append(node("label", "Message"), input), submit));
  const previous = $("panel").querySelector(".transcript")?.scrollTop;
  const focused = document.activeElement?.id === "message";
  const caret = focused ? document.activeElement.selectionStart : 0;
  render(...parts);
  if (previous !== undefined && lastMessageCount === messages.length) transcript.scrollTop = previous;
  else transcript.scrollTop = transcript.scrollHeight;
  lastMessageCount = messages.length;
  if (focused && !input.disabled) { input.focus(); input.setSelectionRange(caret, caret); }
}
async function useObject(id, verb, fields = {}) {
  objectResult = await api("visitor/object", {id, verb, ...fields});
  if (objectResult.reading) {
    const reading = objectResult.reading;
    openReading(reading.subject.toUpperCase(), reading.title, reading.body, reading.provenance);
  } else paintPanel();
}
function showObject() {
  const place = findVisitorPlace(simulation.visitor);
  const key = selection?.key;
  const parts = [];
  if (!selection || selection.type === "place") {
    const viewing = key ?? (mode === "visitor" ? place : undefined);
    parts.push(title(viewing ? world.places[viewing].name : "Explore locations"));
    if (viewing) parts.push(muted(world.places[viewing].description));
    const entries = viewing ? Object.entries(world.objects).filter(([, object]) => object.place === viewing) :
      Object.entries(world.places);
    parts.push(list(entries, ([id, object]) => append(node("li", undefined, "item"),
      button(object.name, () => mapSelect(viewing ? "object" : "place", id), "linklike")),
    "Select a place on the map to view nearby objects."));
    render(...parts);
    return;
  }
  const object = world.objects[key];
  parts.push(title(object.name), muted(world.places[object.place].name), node("p", object.description));
  if (mode !== "visitor") {
    parts.push(muted("Available in this world · " + object.actions.join(", ")));
  } else if (place !== object.place) {
    parts.push(muted("Go to " + world.places[object.place].name + " to interact."));
  } else {
    const controls = [button("Inspect", () => useObject(key, "inspect").then(() => toast("Examined " + object.name)))];
    if (object.actions.includes("browse")) controls.push(button("Browse books", () => useObject(key, "browse")));
    if (object.actions.includes("read") && !object.actions.includes("browse")) {
      controls.push(button("Show readable books", () => {
        objectResult = {results: world.catalog};
        paintPanel();
      }));
    }
    if (object.actions.includes("open")) controls.push(button("Open shared files", () => useObject(key, "open")));
    parts.push(group(...controls));
    if (object.actions.includes("search")) {
      const form = node("form", undefined, "fields"), input = node("input");
      input.placeholder = "Search title, topic or text"; input.required = true; input.maxLength = 160;
      const submit = node("button", "Search"); submit.type = "submit";
      parts.push(append(form, append(node("label", "Local archive search"), input), submit));
      form.addEventListener("submit", event => {
        event.preventDefault();
        run(() => useObject(key, "search", {query: input.value}), submit);
      });
    }
    if (objectResult?.results) {
      parts.push(list(objectResult.results, item => append(node("li", undefined, "item"),
        object.actions.includes("read") ?
          button(item.title, () => useObject(key, "read", {resource: item.id}), "linklike") :
          node("p", item.title), node("small", item.subject)), "No matching books."));
    }
    if (objectResult?.creations) parts.push(list(objectResult.creations, creationItem, "No shared creations."));
  }
  render(...parts);
}
function field(label, key, value, type = "number") {
  const input = node("input");
  input.name = key; input.type = type; input.value = value; input.required = true;
  return append(node("label", label), input);
}
async function loadModels() {
  inventory = await api("models");
  paintPanel();
}
async function archiveRequest(path, data, retry = true) {
  const role = mode;
  if (role !== "admin" && role !== "observer") return;
  if (archiveSession?.role !== role) {
    const opened = await fetch("/api/archive-session", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({mode: role}),
    });
    const result = await opened.json();
    if (!opened.ok) throw new Error(result.error ?? "Could not open the reading panel.");
    archiveSession = {role, token: result.token};
  }
  if (role !== mode) return;
  const headers = {Authorization: "Bearer " + archiveSession.token};
  const settings = data === undefined ? {headers} : {
    method: "POST", headers: {...headers, "Content-Type": "application/json"}, body: JSON.stringify(data),
  };
  const response = await fetch("/api/" + path, settings);
  if (response.status === 403 && retry && role === mode) {
    archiveSession = undefined;
    return archiveRequest(path, data, false);
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error ?? "Internet Archive is unavailable.");
  return result;
}

async function loadResearch() {
  if (researchPending || !(mode === "admin" || (mode === "observer" && tab === "research"))) return;
  const role = mode;
  researchPending = true;
  try {
    const report = await archiveRequest("internet-archive");
    if (mode === role) {
      researchReport = report;
      paintPanel();
    }
  } finally {
    researchPending = false;
  }
}

setInterval(() => {
  if (!stopped && simulation && (tab === "research" || tab === "admin")) run(loadResearch);
}, 4500);

function showAdmin() {
  const {config, status, backups} = simulation;
  const controls = group(
    button(status.paused ? "Resume" : "Pause", () => post("admin/" + (status.paused ? "resume" : "pause")), "primary"),
    button("Single step", () => post("admin/step"), "", !status.paused || status.busy || status.step_pending),
    button("Save snapshot", async () => { const result = await post("admin/backup"); toast("Saved " + result.id); }));
  const statusLine = muted((inventory ? inventory.reachable ? "Ollama reachable" :
    "Ollama unavailable" : "Checking Ollama") + " · simulation worker " + (status.worker_alive ? "online" : "offline"));
  const form = node("form", undefined, "fields");
  const model = node("select");
  model.name = "model";
  for (const name of new Set([config.model, ...(inventory?.models ?? [])])) {
    const option = node("option", name); option.value = name; model.append(option);
  }
  model.value = config.model;
  const fields = [["Decision interval (s)", "interval", 2, 600], ["Timeout (s)", "timeout", 5, 300],
    ["Retries", "retries", 0, 2], ["Context tokens", "context", 4096, 8192], ["Output tokens", "tokens", 192, 1600]];
  const grid = append(node("div", undefined, "grid-fields"), ...fields.map(([label, key, min, max]) => {
    const wrapper = field(label, key, config[key]);
    wrapper.lastChild.min = min; wrapper.lastChild.max = max;
    return wrapper;
  }));
  const apply = node("button", "Apply configuration"); apply.type = "submit";
  form.addEventListener("submit", event => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    for (const [, key] of fields) values[key] = Number(values[key]);
    run(async () => { await post("admin/configure", values); toast("Configuration saved."); }, apply);
  });
  const children = [title("Simulation"), controls, statusLine,
    button("Refresh model list", loadModels, "subtle"), title("Local inference"),
    append(form, append(node("label", "Ollama model"), model), grid, apply)];
  if (researchReport) {
    const enabled = researchReport.enabled;
    children.push(title("Internet Archive"), muted(enabled ? "Read-only online discovery is enabled." : "Online discovery is disabled."),
      button(enabled ? "Disable online discovery" : "Enable online discovery", async () => {
        await archiveRequest("admin/archive-access", {enabled: !enabled});
        await loadResearch();
      }),
      button(researchReport.archive_only ? "Offer local books alongside online discovery" : "Use Internet Archive only while online", async () => {
        await archiveRequest("admin/library-access", {archive_only: !researchReport.archive_only});
        await loadResearch();
      }));
  }
  if (backups.length) {
    const selector = node("select");
    for (const id of backups) {
      const option = node("option", id); option.value = id; selector.append(option);
    }
    children.push(title("Restore a snapshot"), append(node("label", "Saved snapshot"), selector),
      group(button("Restore snapshot", async () => {
        if (!confirm("Restore this snapshot? The current world will be saved to a separate snapshot first.")) return;
        await post("admin/restore", {id: selector.value});
        archivedEvents = [];
        toast("Snapshot restored.");
      }, "", !status.paused || status.busy || status.step_pending)));
  }
  children.push(group(button("Stop simulation", async () => {
    if (!confirm("Save the world and stop the backend?")) return;
    await api("admin/shutdown", {});
    stopped = true;
    $("connection").textContent = "Stopped";
    $("light").className = "offline";
    $("map-error").textContent = "World stopped. Launch YGGDRASIL to reconnect.";
    $("map-error").hidden = false;
    $("phase").textContent = "Backend stopped";
  }, "danger")));
  const prior = $("panel").querySelector("form");
  if (prior && prior.dataset.modified === "yes") {
    const values = new FormData(prior);
    for (const [name, value] of values) if (form.elements[name]) form.elements[name].value = value;
    form.dataset.modified = "yes";
  }
  form.addEventListener("input", () => { form.dataset.modified = "yes"; });
  form.addEventListener("submit", () => { delete form.dataset.modified; });
  render(...children);
}

async function refresh() {
  if (stopped) return;
  const started = performance.now();
  const fresh = await api("state");
  if (changedVisitor > started && simulation) {
    fresh.visitor = simulation.visitor;
    fresh.can_talk = simulation.can_talk;
  }
  simulation = fresh;
  renderer.state(simulation);
  $("connection").textContent = "Local world online";
  $("light").className = "online";
  $("map-error").hidden = true;
  paintPresence();
  paintPanel();
}
async function poll() {
  if (stopped) return;
  try {
    if (!world) {
      world = await api("world");
      renderer = worldRenderer($("map"), world, mapSelect);
    }
    await refresh();
  } catch {
    $("connection").textContent = "Backend offline";
    $("light").className = "offline";
    $("map-error").textContent = "Waiting for the local backend";
    $("map-error").hidden = false;
  } finally { if (!stopped) setTimeout(poll, 900); }
}

document.querySelectorAll("[data-mode]").forEach(item =>
  item.addEventListener("click", () => changeMode(item.dataset.mode)));
$("follow").addEventListener("click", () => {
  following = !following;
  $("follow").setAttribute("aria-pressed", following);
  $("follow").textContent = following ? "Show entire world" : "Follow inhabitant";
  renderer?.follow(following);
});
document.addEventListener("keydown", event => {
  const key = event.key.toLowerCase();
  if (mode !== "visitor" || !simulation?.visitor.active || !(key in directions) ||
      event.target.closest("input,textarea,select,[contenteditable]") || $("reader").open) return;
  event.preventDefault();
  keys.add(key);
});
document.addEventListener("keyup", event => keys.delete(event.key.toLowerCase()));
window.addEventListener("blur", () => { keys.clear(); pad = null; });
for (const control of $("dpad").children) {
  control.addEventListener("pointerdown", event => {
    control.setPointerCapture(event.pointerId);
    pad = control.dataset.dir.split(",").map(Number);
  });
  for (const kind of ["pointerup", "pointercancel", "lostpointercapture"]) {
    control.addEventListener(kind, () => { pad = null; });
  }
}
setInterval(async () => {
  if (moveInFlight || mode !== "visitor" || !simulation?.visitor.active || (!keys.size && !pad) || stopped) return;
  const sum = [...keys].map(key => directions[key]).reduce(([x, y], [dx, dy]) => [x + dx, y + dy], [0, 0]);
  const [dx, dy] = pad ?? sum.map(Math.sign);
  if (!dx && !dy) return;
  moveInFlight = true;
  try {
    const result = await api("visitor/move", {dx, dy});
    changedVisitor = performance.now();
    simulation.visitor = result.visitor;
    simulation.can_talk = result.can_talk;
    renderer.visitor(simulation.visitor);
    paintPresence();
    paintPanel();
  } catch (error) { toast(error.message); }
  finally { moveInFlight = false; }
}, 62);
changeMode("observer");
poll();
