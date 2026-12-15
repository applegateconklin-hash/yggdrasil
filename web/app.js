import {worldRenderer} from "/world.js";
import {createConversation} from "/conversation.js";
import {createMail} from "/mail.js";
import {createWatchtowerDialog} from "/watchtower.js";

const $ = id => document.getElementById(id);
const icons = {moving: "›", reading: "▤", researching: "⌕", writing: "✎", resting: "☾",
  conversing: "❞", creating: "✦", reflecting: "◇", idle: "·", exploring: "◉"};
const modes = {
  observer: [["resident", "Identity"], ["archive", "Personal Archive"], ["events", "Events"], ["creations", "Creations"], ["object", "Inspect"]],
  visitor: [["talk", "Conversation"], ["object", "Interact"], ["creations", "Shared"]],
  mail: [["mail", "Correspondence"]],
  admin: [["admin", "Controls"], ["events", "History"], ["creations", "Creations"]],
};
const directions = {arrowup: [0, -1], w: [0, -1], arrowdown: [0, 1], s: [0, 1],
  arrowleft: [-1, 0], a: [-1, 0], arrowright: [1, 0], d: [1, 0]};
let world, simulation, renderer, mode = "observer", tab = "resident", following = false;
let selection, inventory, objectResult, toastTimer, signature, archivedEvents = [], olderCreations = [];
let moreCreations = true;
let keys = new Set(), pad = null, moveInFlight = false, changedVisitor = 0;
let stopped = false;
let sessionToken, openingSession, viewRevision = 0, changingMode = false;
let client, refreshingClient;
const pairing = createWatchtowerDialog(message => toast(message));
let deviceState, deviceCode;
let archiveOptions = {section: "writings", q: "", category: "", from: "", to: ""};
let archiveResults, archiveSerial = 0;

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
async function openSession(next) {
  const previous = sessionToken;
  const headers = {"Content-Type": "application/json"};
  if (client?.transport === "private") headers["X-Yggdrasil-CSRF"] = client.csrf;
  else if (previous) headers.Authorization = `Bearer ${previous}`;
  const response = await fetch("/api/session", {
    method: "POST",
    headers,
    body: JSON.stringify({mode: next}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error ?? "Could not open a local session.");
  if (client?.transport === "private") client = {...client, mode: result.mode, csrf: result.csrf};
  else sessionToken = result.token;
}

async function syncClient() {
  const next = await pairing.query();
  const previous = client;
  client = next;
  document.querySelectorAll("[data-mode]").forEach(control => {
    control.hidden = !next.modes?.includes(control.dataset.mode);
  });
  if (!next.paired) {
    if (previous?.paired) {
      viewRevision++;
      archiveResults = undefined;
      simulation = undefined;
      archivedEvents = [];
      olderCreations = [];
      objectResult = undefined;
      selection = undefined;
      if ($("reader").open) $("reader").close();
      for (const id of ["reading-body", "reading-title", "reading-source", "reading-type", "resident-name",
        "location", "activity", "phase", "monogram", "diagnostic", "mail-unread"]) $(id).textContent = "";
      talk.reset();
      mail.reset();
      $("dpad").hidden = true;
      render();
      renderer?.state(undefined);
    }
    return;
  }
  if (next.transport === "private" && (mode !== next.mode || previous?.archive !== next.archive || !previous?.paired)) {
    viewRevision++;
    archiveResults = undefined;
    simulation = undefined;
    if ($("reader").open) $("reader").close();
    $("reading-body").textContent = "";
    render();
    paintMode(next.mode);
  }
}

async function api(path, data, retry = true) {
  const remote = client?.transport === "private";
  if (remote && !client.paired) throw new Error("Pair this device on the Windows host.");
  if (!remote && !sessionToken) {
    openingSession ??= openSession(mode).finally(() => { openingSession = undefined; });
    await openingSession;
  }
  const token = sessionToken, revision = viewRevision;
  const options = {headers: remote ? {} : {Authorization: `Bearer ${token}`}};
  if (data !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    if (remote) options.headers["X-Yggdrasil-CSRF"] = client.csrf;
    options.body = JSON.stringify(data);
  }
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (revision !== viewRevision) throw new Error("The viewing mode changed.");
  if (remote && (response.status === 401 || (response.status === 403 && data !== undefined)) && retry) {
    refreshingClient ??= syncClient().finally(() => { refreshingClient = undefined; });
    await refreshingClient;
    if (response.status === 401 && client.paired && revision === viewRevision) return api(path, data, false);
  }
  if (!remote && response.status === 401 && retry && !changingMode && token === sessionToken) {
    sessionToken = undefined;
    return api(path, data, false);
  }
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
  if (next === "archive" && !archiveResults) run(() => loadArchive());
}
function paintMode(next) {
  mode = next;
  keys.clear(); pad = null;
  document.querySelectorAll("[data-mode]").forEach(control => {
    if (control.dataset.mode === mode) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  });
  const entries = modes[mode].filter(([key]) => client?.archive !== false || !["archive", "events"].includes(key));
  $("tabs").replaceChildren(...entries.map(([key, name]) => {
    const control = button(name, () => changeTab(key));
    control.dataset.tab = key;
    return control;
  }));
  signature = undefined;
  olderCreations = [];
  moreCreations = true;
  changeTab(entries[0][0]);
  paintPresence();
  if (mode === "admin") { run(loadModels); run(loadDevices); }
}
async function changeMode(next) {
  if (changingMode || next === mode || (client && !client.modes?.includes(next))) return;
  changingMode = true;
  viewRevision++;
  archiveSerial++;
  try {
    if (openingSession) await openingSession;
    await openSession(next);
    archiveResults = undefined;
    if ($("reader").open) $("reader").close();
    $("reading-body").textContent = "";
    $("reading-title").textContent = "";
    render();
    simulation = undefined;
    paintMode(next);
    await refresh();
  } finally { changingMode = false; }
}
function mapSelect(type, key) {
  selection = {type, key};
  objectResult = undefined;
  renderer.select(key);
  const interactMode = ["admin", "mail"].includes(mode) ? "observer" : mode;
  run(async () => {
    if (interactMode !== mode) await changeMode(interactMode);
    signature = undefined;
    changeTab("object");
  });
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
  $("mail-unread").textContent = simulation.mail_unread > 99 ? "99+" : String(simulation.mail_unread ?? "");
  $("mail-unread").hidden = !simulation.mail_unread;
  $("dpad").hidden = mode !== "visitor" || !simulation.controls_visit;
  $("map-hint").textContent = mode === "visitor" && visitor.active ?
    "Walk with WASD, arrows or the pad" : "Drag to pan · Select a place to inspect";
}

function paintPanel() {
  if (!simulation || !world) return;
  const {identity, creations, messages, events, config, status, backups, visitor, can_talk: close} = simulation;
  const relevant = {
    resident: () => [identity, simulation.relationship, events.filter(e => e.origin === "inhabitant").slice(0, 3)],
    events: () => [events, archivedEvents],
    archive: () => [archiveResults, archiveOptions],
    creations: () => [creations, olderCreations, moreCreations],
    mail: () => [identity?.name, simulation.mail_unread],
    talk: () => [messages, simulation.message_before, simulation.visit, simulation.controls_visit, visitor.active, findVisitorPlace(visitor), close, identity?.name, status.paused],
    object: () => [selection, objectResult, findVisitorPlace(visitor)],
    admin: () => [config, status.paused, status.busy, status.step_pending, status.error, backups, inventory, deviceState, deviceCode, simulation.ecology?.populations],
  }[tab]();
  const next = JSON.stringify([mode, tab, relevant]);
  if (signature === next) return;
  signature = next;
  ({
    resident: showResident, archive: showArchive, events: showEvents, creations: showCreations, talk: showTalk,
    object: showObject, admin: showAdmin, mail: showMail,
  })[tab]();
}
function showResident() {
  const {identity, relationship, events} = simulation;
  if (!identity) {
    render(title("Identity"), muted("The inhabitant can choose a name and a self-description in its first decision."));
    return;
  }
  if (!identity.description) {
    render(title(identity.name), muted(simulation.activity.label));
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
  if (relationship?.encounters) parts.push(muted(
    relationship.encounters + " visits from Rigr · " + relationship.exchanges + " inhabitant messages"));
  parts.push(title("Recent activity"), eventList(events.filter(e => e.origin === "inhabitant").slice(0, 3)));
  render(...parts);
}
async function loadArchive(cursor) {
  const serial = ++archiveSerial, revision = viewRevision;
  const {section, ...options} = archiveOptions;
  const query = new URLSearchParams(Object.entries(options).filter(([, value]) => value));
  if (cursor) query.set("before", cursor);
  const results = await api(`archive/${section}?${query}`);
  if (serial !== archiveSerial || revision !== viewRevision || mode === "visitor") return;
  archiveResults = results;
  signature = undefined;
  paintPanel();
}

function showArchive() {
  const form = node("form", undefined, "fields");
  const sections = {writings: "Writings and journal", memories: "Memories and discoveries",
    profile: "Interests, projects and self-description", life: "Life history"};
  const section = node("select");
  section.name = "section";
  for (const [name, label] of Object.entries(sections)) {
    const option = node("option", label); option.value = name; section.append(option);
  }
  section.value = archiveOptions.section;
  const search = field("Search full text", "q", archiveOptions.q, "search");
  search.lastChild.maxLength = 140;
  const filters = node("details");
  filters.append(node("summary", "Filters"), field("Category", "category", archiveOptions.category, "text"),
    field("From date", "from", archiveOptions.from, "date"), field("Through date", "to", archiveOptions.to, "date"));
  const submit = node("button", "Search archive");
  submit.type = "submit";
  form.append(append(node("label", "Collection"), section), search, filters, submit);
  form.querySelectorAll("input").forEach(input => { input.required = false; });
  form.addEventListener("submit", event => {
    event.preventDefault();
    archiveOptions = Object.fromEntries(new FormData(form));
    run(() => loadArchive(), submit);
  });

  const records = archiveResults?.items ?? [];
  const children = [title("Personal Archive"), form,
    list(records, item => {
      const label = item.title || item.kind;
      return append(node("li"),
        button(label, async () => {
          const revision = viewRevision;
          const data = await api(`archive/${archiveOptions.section}/${item.id}`);
          if (revision === viewRevision && tab === "archive") {
            openReading(data.kind, data.title, data.body,
              `${new Date(data.recorded_at).toLocaleString()} · Event ${data.event_id}`);
          }
        }, "subtle"),
        node("small", `${item.kind} · ${new Date(item.recorded_at).toLocaleString()}`),
        item.excerpt ? muted(item.excerpt) : node("span")
      );
    }, archiveResults ? "No matching records." : "Loading archive…")];
  if (archiveResults?.next) children.push(button("Older matches", () => loadArchive(archiveResults.next)));
  if (records.length) children.push(button("Newest matches", () => loadArchive()));
  render(...children);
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
    const record = await api("creations/" + encodeURIComponent(item.id));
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
      const page = await api("creations?before=" + cursor.updated_event);
      olderCreations.push(...page);
      moreCreations = page.length === 48;
      paintPanel();
    }));
  }
  render(...children);
}
const mail = createMail({node, append, button, api, report: toast, openReading});
function showMail() {
  if (!$("panel").contains(mail.root)) render(mail.root);
  run(() => mail.update(simulation.identity?.name ?? "Inhabitant"));
}
setInterval(() => {
  if (mode === "mail" && tab === "mail" && document.visibilityState === "visible") showMail();
}, 12_000);

const talk = createConversation({
  node, append, button, api, refresh, onFarewell: () => changeMode("observer"), report: toast,
});
function showTalk() {
  const place = world.places[findVisitorPlace(simulation.visitor)]?.name ?? "Connecting paths";
  if (!$("panel").contains(talk.root)) render(talk.root);
  talk.update(simulation, place);
}

setInterval(() => {
  if (mode !== "visitor" || !simulation?.controls_visit || document.visibilityState !== "visible") return;
  void api("visitor/presence", {visit: simulation.visit}).catch(() => {});
}, 10_000);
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
async function loadDevices() {
  if (mode !== "admin" || client?.transport === "private") return;
  deviceState = await api("watchtower-admin");
  paintPanel();
}

function deviceControls() {
  const block = node("section", undefined, "device-controls");
  block.append(title("WATCHTOWER devices"));
  if (!deviceState?.enabled) {
    block.append(muted("Private networking is disabled."));
    return block;
  }
  const form = node("form", undefined, "fields");
  for (const [value, label] of [["observer", "Read the Personal Archive"], ["visitor", "Enter as a visitor"],
    ["mail", "Read and send letters"]]) {
    const field = node("input");
    field.type = "checkbox"; field.name = "mode"; field.value = value;
    form.append(append(node("label", label), field));
  }
  const start = node("button", "Create pairing code");
  start.type = "submit";
  form.append(start);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      deviceCode = await api("admin/watchtower/challenge", {modes: new FormData(form).getAll("mode")});
      const issued = deviceCode;
      const expiry = deviceCode.expires_in;
      setTimeout(() => { if (deviceCode === issued) { deviceCode = undefined; paintPanel(); } }, expiry * 1000);
      paintPanel();
    }, start);
  });
  block.append(form);
  if (deviceCode) block.append(muted("Enter this code on the private device within five minutes."),
    node("code", deviceCode.code), button("Copy code", () => navigator.clipboard.writeText(deviceCode.code), "subtle"));
  block.append(button("Refresh device requests", loadDevices, "subtle"));
  for (const request of deviceState.pending) {
    const description = `${request.label} · confirmation ${request.confirmation} · ${request.modes.join(", ")}`;
    block.append(append(node("div", undefined, "device-row"), node("p", description),
      button("Approve device", async () => {
        await api("admin/watchtower/approve", {id: request.id});
        deviceCode = undefined;
        await loadDevices();
      })));
  }
  for (const device of deviceState.devices) {
    block.append(append(node("div", undefined, "device-row"), node("p", `${device.label} · ${device.modes.join(", ")}`),
      button("Revoke device", async () => {
        await api("admin/watchtower/revoke", {id: device.id});
        await loadDevices();
      })));
  }
  return block;
}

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
    ["Retries", "retries", 0, 2], ["Reply grace (real seconds)", "reply_grace", 10, 300], ["Context tokens", "context", 4096, 8192], ["Output tokens", "tokens", 192, 1600]];
  const grid = append(node("div", undefined, "grid-fields"), ...fields.map(([label, key, min, max]) => {
    const wrapper = field(label, key, config[key] ?? (key === "reply_grace" ? 90 : ""));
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
  const environment = simulation.ecology;
  if (environment) {
    const wildlifeForm = node("form", undefined, "fields");
    wildlifeForm.id = "wildlife-configuration";
    const bounds = {squirrel: 12, songbird: 24, mouse: 8, butterfly: 16, frog: 6};
    const populationFields = Object.entries(environment.populations).map(([species, count]) => {
      const control = field(species[0].toUpperCase() + species.slice(1), species, count);
      control.lastChild.min = 0;
      control.lastChild.max = bounds[species];
      return control;
    });
    const save = node("button", "Save populations"); save.type = "submit";
    wildlifeForm.append(append(node("div", undefined, "grid-fields"), ...populationFields), save);
    const previous = $("wildlife-configuration");
    if (previous?.dataset.modified) {
      for (const [species, value] of new FormData(previous)) wildlifeForm.elements[species].value = value;
      wildlifeForm.dataset.modified = "yes";
    }
    wildlifeForm.addEventListener("input", () => { wildlifeForm.dataset.modified = "yes"; });
    wildlifeForm.addEventListener("submit", event => {
      event.preventDefault();
      const counts = Object.fromEntries([...new FormData(wildlifeForm)].map(([key, value]) => [key, Number(value)]));
      delete wildlifeForm.dataset.modified;
      run(async () => { await post("admin/ecology", counts); toast("Populations saved."); }, save);
    });
    children.push(title("Ecology"), muted(environment.worker_alive ? "Environmental simulation online" : "Environmental simulation offline"),
      button(config.quiet ? "Restore normal activity" : "Use quiet mode", async () => {
        const quiet = !config.quiet;
        await post("admin/configure", {quiet});
        toast(quiet ? "Quiet mode enabled." : "Normal activity restored.");
      }), wildlifeForm);
  }
  children.push(deviceControls());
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
  const started = performance.now(), revision = viewRevision;
  const fresh = await api("state");
  if (revision !== viewRevision) return;
  if (changedVisitor > started && simulation) {
    fresh.visitor = simulation.visitor;
    fresh.can_talk = simulation.can_talk;
  }
  simulation = fresh;
  renderer?.state(simulation);
  $("connection").textContent = client?.transport === "private" ? "Private connection online" : "Local world online";
  $("light").className = "online";
  $("map-error").hidden = true;
  paintPresence();
  paintPanel();
}
async function poll() {
  if (stopped) return;
  try {
    if (changingMode) return;
    if (!client || !client.paired) await syncClient();
    if (!client?.paired) return;
    if (!world) {
      world = await api("world");
      renderer = worldRenderer($("map"), world, mapSelect, () => setFollow(false), (x, y) => api(`terrain/${x}/${y}`));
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
  item.addEventListener("click", () => run(() => changeMode(item.dataset.mode), item)));
function setFollow(value) {
  following = value;
  $("follow").setAttribute("aria-pressed", following);
  $("follow").textContent = following ? "Stop following" : "Follow inhabitant";
  renderer?.follow(following);
}
$("follow").addEventListener("click", () => setFollow(!following));
$("village-view").addEventListener("click", () => { setFollow(false); renderer?.village(); });
$("zoom-in").addEventListener("click", () => renderer?.zoom(1.22));
$("zoom-out").addEventListener("click", () => renderer?.zoom(1 / 1.22));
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
  if (moveInFlight || mode !== "visitor" || !simulation?.controls_visit || (!keys.size && !pad) || stopped) return;
  const sum = [...keys].map(key => directions[key]).reduce(([x, y], [dx, dy]) => [x + dx, y + dy], [0, 0]);
  const [dx, dy] = pad ?? sum.map(Math.sign);
  if (!dx && !dy) return;
  moveInFlight = true;
  try {
    const result = await api("visitor/move", {dx, dy, visit: simulation.visit});
    changedVisitor = performance.now();
    simulation.visitor = result.visitor;
    simulation.can_talk = result.can_talk;
    renderer.visitor(simulation.visitor);
    paintPresence();
    paintPanel();
  } catch (error) { toast(error.message); }
  finally { moveInFlight = false; }
}, 62);
paintMode("observer");
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
poll();
