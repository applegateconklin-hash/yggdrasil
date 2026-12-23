import {archiveReading} from "/archive-reader.js";
import {createFoundry} from "/foundry.js";
import {createWorldManager} from "/world-manager.js";
import {worldRenderer} from "/world.js";
import {createConversation} from "/conversation.js";
import {createStewardship} from "/stewardship.js";
import {createMail} from "/mail.js";
import {createAmbientAudio} from "/sky.js";
import {createWatchtowerDialog} from "/watchtower.js";
import {createTestLab} from "/test-lab.js";

const $ = id => document.getElementById(id);
const icons = {moving: "›", reading: "▤", researching: "⌕", writing: "✎", resting: "☾",
  conversing: "❞", creating: "✦", reflecting: "◇", idle: "·", exploring: "◉"};
const modes = {
  observer: [["resident", "Identity"], ["archive", "Personal Archive"], ["research", "Internet Archive"], ["sky", "Sky"], ["events", "Events"], ["creations", "Creations"], ["object", "Inspect"]],
  visitor: [["talk", "Conversation"], ["object", "Interact"], ["creations", "Shared"]],
  mail: [["mail", "Correspondence"]],
  foundry: [["foundry", "Materials"]],
  lab: [["test-lab", "Experiments"]],
  admin: [["admin", "Controls"], ["world-manager", "World Manager"], ["test-lab", "Test Lab"], ["foundry", "Foundry"], ["stewardship", "Stewardship"], ["events", "History"], ["creations", "Creations"]],
};
const directions = {arrowup: [0, -1], w: [0, -1], arrowdown: [0, 1], s: [0, 1],
  arrowleft: [-1, 0], a: [-1, 0], arrowright: [1, 0], d: [1, 0]};
let world, simulation, renderer, mode = "observer", tab = "resident", following = false;
let selection, inventory, objectResult, toastTimer, signature, archivedEvents = [], olderCreations = [];
let moreCreations = true;
let keys = new Set(), pad = null, moveInFlight = false, changedVisitor = 0;
let stopped = false;
let sessionToken, openingSession, viewRevision = 0, changingMode = false;
let buildInfo;
let client, refreshingClient;
const pairing = createWatchtowerDialog(message => toast(message));
const skyAudio = createAmbientAudio({control: $("sky-audio"), slider: $("sky-volume"), report: message => toast(message)});
setInterval(() => { if (renderer && simulation) skyAudio(simulation, world, mode, renderer.residentForAudio()); }, 270);
let deviceState, deviceCode;
let archiveOptions = {section: "writings", q: "", category: "", from: "", to: ""};
let archiveResults, archiveSerial = 0;
let researchReport, researchPending;
let feedTab = "events", inspectorTab = "resident", feedFollowing = true, feedSeen = 0;
let decisionRows = null, feedScroll = {}, feedPaging = false, feedSignature;
let decisionPending = false, decisionFetched = 0;
let renderedScope;
const resumedWorldManager = sessionStorage.getItem("world-manager-reload");
sessionStorage.removeItem("world-manager-reload");
const foundry = createFoundry({node, append, api, report: toast});
const testLab = createTestLab({api, report: toast});
const manager = createWorldManager(api, {report: toast, reload: message => {
  sessionStorage.setItem("world-manager-reload", message);
  location.reload();
}});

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
function render(...children) {
  const panel = $("panel"), scope = mode + ":" + tab;
  const keep = renderedScope === scope;
  const active = keep && panel.contains(document.activeElement) ? document.activeElement : null;
  const activeKey = active && (active.name ? `[name="${CSS.escape(active.name)}"]` : active.id ? `#${CSS.escape(active.id)}` : null);
  const activeIndex = activeKey ? [...panel.querySelectorAll(activeKey)].indexOf(active) : -1;
  const values = keep ? [...panel.querySelectorAll("input,select,textarea")].map(control => ({
    key: control.name ? `[name="${CSS.escape(control.name)}"]` : control.id ? `#${CSS.escape(control.id)}` : null,
    index: control.name ? [...panel.querySelectorAll(`[name="${CSS.escape(control.name)}"]`)].indexOf(control) : 0,
    value: control.value, checked: "checked" in control ? control.checked : undefined,
    scrollTop: control.scrollTop, modified: control.form?.dataset.modified,
  })) : [];
  panel.replaceChildren(...children);
  for (const saved of values) {
    if (!saved.key) continue;
    const control = panel.querySelectorAll(saved.key)[saved.index];
    if (!control) continue;
    control.value = saved.value;
    if (saved.checked !== undefined) control.checked = saved.checked;
    control.scrollTop = saved.scrollTop;
    if (saved.modified) control.form.dataset.modified = saved.modified;
  }
  if (activeKey) panel.querySelectorAll(activeKey)[activeIndex]?.focus({preventScroll: true});
  renderedScope = scope;
}
function localTime(value, options = {}) {
  return value ? new Date(value).toLocaleString(undefined, options) + " · " +
    (Intl.DateTimeFormat().resolvedOptions().timeZone || "local time") : "Time unavailable";
}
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
  $("world-controls").hidden = !next.world_controls || !next.paired;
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
        "location", "activity", "phase", "monogram", "diagnostic", "mail-unread", "clock", "sky-state"]) $(id).textContent = "";
      talk.reset();
      mail.reset();
      $("dpad").hidden = true;
      render();
      renderer?.state(undefined);
      resetFeed();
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

async function api(path, data, retry = true, download = false) {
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
  const result = response.ok && download ? await response.blob() : await response.json();
  if (revision !== viewRevision) throw new Error("The viewing mode changed.");
  if (remote && (response.status === 401 || (response.status === 403 && data !== undefined)) && retry) {
    refreshingClient ??= syncClient().finally(() => { refreshingClient = undefined; });
    await refreshingClient;
    if (response.status === 401 && client.paired && revision === viewRevision) return api(path, data, false, download);
  }
  if (!remote && response.status === 401 && retry && !changingMode && token === sessionToken) {
    sessionToken = undefined;
    return api(path, data, false, download);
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
  $("world-layout").dataset.tab = tab;
  for (const item of $("tabs").children) {
    if (item.dataset.tab === tab) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  $("tabs").setAttribute("aria-label", mode === "admin" ? "Administrator sections" : "World panels");
  paintPanel();
  if (next === "archive" && !archiveResults) run(() => loadArchive());
  if (next === "research" || next === "admin") run(loadResearch);
  if (next === "world-manager") run(manager.renew);
  if (next === "foundry") run(foundry.renew);
  if (next === "test-lab") run(testLab.renew);
}
function paintMode(next) {
  mode = next;
  $("world-layout").dataset.mode = mode;
  keys.clear(); pad = null;
  resetFeed();
  document.querySelectorAll("[data-mode]").forEach(control => {
    if (control.dataset.mode === mode) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  });
  const entries = modes[mode].filter(([key]) =>
    (key !== "research" || client?.transport !== "private") &&
    (client?.archive !== false || !["archive", "events"].includes(key)));
  $("tabs").replaceChildren(...entries.map(([key, name]) => {
    const control = button(name, () => changeTab(key));
    control.dataset.tab = key;
    return control;
  }));
  $("tabs").hidden = mode === "observer";
  $("inspector-tabs").hidden = mode !== "observer";
  signature = undefined;
  olderCreations = [];
  moreCreations = true;
  changeTab(entries[0][0]);
  paintPresence();
  if (mode === "admin") { run(loadModels); run(loadDevices); run(loadBuildInfo); }
}
async function loadBuildInfo() {
  buildInfo = await api("admin/build-info");
  if (tab === "admin") { signature = undefined; paintPanel(); }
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
  const interactMode = ["admin", "mail", "foundry", "lab"].includes(mode) ? "observer" : mode;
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
  $("location").setAttribute("aria-label", "Resident location: " + place);
  $("world-identity").textContent = simulation.world_id ? "· " + simulation.world_id : "";
  const selectedPlace = selection?.type === "place" ? world.places[selection.key]?.name :
    selection?.type === "object" ? world.places[world.objects[selection.key]?.place]?.name : null;
  $("place-context").textContent = "Resident location: " + place + " · Selected place: " + (selectedPlace || "none");
  $("activity").textContent = activity.kind === "moving" && !moving ?
    "Arrived at " + world.places[simulation.place].name : activity.label;
  $("phase").textContent = status.stopping ? "Stopping" : status.busy ? "Thinking · local inference" :
    status.paused ? "Autonomy paused" : status.phase === "unavailable" ? "Model unavailable" :
    status.phase === "error" ? "Decision held for retry" : "Autonomy running";
  $("activity-icon").textContent = status.busy ? "…" : status.paused ? "Ⅱ" :
    alert ? "!" : (icons[activity.kind] ?? "◇");
  $("diagnostic").hidden = !status.error;
  $("diagnostic").textContent = status.error ?? "";
  const sky = simulation.sky;
  if (sky) {
    const days = 1 + Math.floor((sky.clock_epoch - Date.UTC(2000, 2, 20) / 1000) / 86400);
    const date = sky.mode === "shared" ? sky.civil.slice(0, 10) : "Day " + String(days).padStart(2, "0");
    $("clock").textContent = date + " · " + sky.civil.slice(11, 16);
    $("sky-state").textContent = [sky.label, sky.status].filter(Boolean).join(" · ");
  }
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
    resident: () => [identity, simulation.relationship, simulation.companion?.name, simulation.companion?.familiarity,
      simulation.companion?.state, events.filter(e => e.origin === "inhabitant").slice(0, 3), simulation.intentions],
    events: () => [events, archivedEvents],
    sky: () => [simulation.sky?.status, simulation.sky?.label, simulation.sky?.conditions, simulation.sky?.forecast],
    archive: () => [archiveResults, archiveOptions],
    research: () => researchReport,
    creations: () => [creations, olderCreations, moreCreations],
    "world-manager": () => [],
    "test-lab": () => [],
    foundry: () => [],
    stewardship: () => [simulation.events?.filter(item => item.origin === "owner" || item.kind === "proposal").slice(0, 5)],
    mail: () => [identity?.name, simulation.mail_unread],
    talk: () => [messages, simulation.message_before, simulation.visit, simulation.controls_visit, visitor.active, findVisitorPlace(visitor), close, identity?.name, status.paused],
    object: () => [selection, objectResult, findVisitorPlace(visitor),
      selection?.type === "world-item" ? simulation.world_items.find(item => item.id === selection.key) : null],
    admin: () => [config, status.paused, status.busy, status.step_pending, status.error, backups, simulation.world_manager,
      inventory, deviceState, deviceCode, simulation.ecology?.populations, researchReport?.enabled,
      researchReport?.archive_only, simulation.decision_diagnostics],
  }[tab]();
  const next = JSON.stringify([mode, tab, relevant]);
  if (signature === next) return;
  signature = next;
  ({
    resident: showResident, archive: showArchive, events: showEvents, creations: showCreations, talk: showTalk,
    "world-manager": () => render(manager.root),
    "test-lab": showTestLab,
    foundry: () => render(foundry.root),
    research: () => render(archiveReading(researchReport)), object: showObject, admin: showAdmin, mail: showMail, sky: showSky, stewardship: showStewardship,
  })[tab]();

}
function showTestLab() {
  const sections = [title("WATCHTOWER Test Lab")];
  if (client?.transport === "local") {
    const link = node("a", "Open standalone WATCHTOWER Test Lab");
    link.href = "http://127.0.0.1:18765/";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "button-link";
    sections.push(muted("The standalone Test Lab uses its own backend. Start it with its desktop shortcut; opening this link does not stop or switch the current world."), link);
  }
  sections.push(testLab.root);
  render(...sections);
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
  if (simulation.companion) {
    const pet = simulation.companion;
    parts.push(title("Companion"), muted((pet.name || "Unnamed cat") + " · " + pet.state));
  }
  if (relationship?.encounters) parts.push(muted(
    relationship.encounters + " visits from Matthew · " + relationship.exchanges + " inhabitant messages"));
  if (simulation.intentions?.length) {
    parts.push(title("Current intentions"), list(simulation.intentions, item =>
      append(node("li", undefined, "item"), node("p", item.title), muted(item.note),
        node("small", [item.status, item.progress?.kind,
          item.progress?.saved_page && "Saved page " + item.progress.saved_page,
          item.progress?.last_read_page && "Read page " + item.progress.last_read_page].filter(Boolean).join(" · "))), ""));
  }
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
    profile: "Interests, projects and self-description", versions: "Writing revisions", life: "Life history"};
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
              `${localTime(data.recorded_at)} · Event ${data.event_id}`);
          }
        }, "subtle"),
        node("small", `${item.kind} · ${localTime(item.recorded_at)}`),
        item.excerpt ? muted(item.excerpt) : node("span")
      );
    }, archiveResults ? "No matching records." : "Loading archive…")];
  if (archiveResults?.next) children.push(button("Older matches", () => loadArchive(archiveResults.next)));
  if (records.length) children.push(button("Newest matches", () => loadArchive()));
  render(...children);
}

function showSky() {
  const sky = simulation.sky;
  if (!sky) { render(title("Sky"), muted("Weather is unavailable.")); return; }
  const values = sky.conditions;
  const read = (key, label) => values[key] == null ? null : node("li", label + " " + values[key] + sky.units[key]);
  const data = [read("temperature_c", "Temperature"), read("cloud_pct", "Cloud cover"),
    read("wind_kmh", "Wind"), read("visibility_m", "Visibility"), read("rain_mm", "Rain"), read("snow_cm", "Snow")]
    .filter(Boolean);
  const sunrise = sky.sunrise?.slice(11, 16) ?? "—", sunset = sky.sunset?.slice(11, 16) ?? "—";
  const sections = [title(sky.label), muted(sky.source + " · " + sky.status), append(node("ul", undefined, "sky-readings"), ...data),
    muted([sky.season, "Moon " + sky.moon.name, "Sunrise " + sunrise, "Sunset " + sunset].join(" · "))];
  if (sky.sample) sections.push(muted("Sample " + localTime(sky.sample)));
  if (sky.retrieved) sections.push(muted("Retrieved " + localTime(sky.retrieved)));
  if (sky.forecast.length) sections.push(title("Next hours"), list(sky.forecast.slice(0, 8), hour =>
    node("li", [hour.civil.slice(11, 16), hour.temperature_c == null ? "—" : hour.temperature_c + "°C",
      hour.rain_mm == null ? "Unknown precipitation" : hour.rain_mm + " mm rain"].join(" · ")), ""));
  if (sky.mode === "shared" && sky.source === "Open-Meteo weather model") {
    const attribution = node("a", "Weather data by Open-Meteo");
    attribution.href = "https://open-meteo.com/";
    attribution.rel = "noopener noreferrer";
    attribution.target = "_blank";
    sections.push(attribution);
  }
  render(...sections);
}

function eventList(events) {
  return list(events, event => append(node("li", undefined, "event"), node("p", event.display || event.summary),
    node("small", String(event.id) + " · " + event.origin.toUpperCase() + " · " +
      localTime(event.utc, {hour: "2-digit", minute: "2-digit"}),
    event.origin === "admin" ? "admin" : "")), "No events recorded.");
}
function paintFeed() {
  const host = $("feed-content");
  if (!host) return;
  if (!simulation || !["observer", "admin"].includes(mode) || client?.archive === false) {
    host.replaceChildren(muted("Activity archive is unavailable in this viewing mode."));
    return;
  }
  const oldTop = host.scrollTop;
  feedScroll[feedTab] = oldTop;

  const events = [...new Map([...simulation.events, ...archivedEvents].map(e => [e.id, e])).values()]
    .sort((a,b) => b.id-a.id);
  let rows = [];
  if (feedTab === "events") {
    const groups=[];
    for (const e of events) {
      const prev=groups.at(-1);
      if (prev && prev.at(-1).id===e.id+1 && (prev[0].display || prev[0].summary)===(e.display || e.summary) && prev[0].origin===e.origin && prev[0].kind===e.kind) prev.push(e);
      else groups.push([e]);
    }
    rows=groups.map(group=>{
      const e=group[0], row=node(group.length>1?"details":"article",undefined,"feed-record");
      row.dataset.event = String(e.id);
      const line=node(group.length>1?"summary":"p",e.display || e.summary); row.append(line);
      if(group.length>1) line.append(node("small",` · ${group.length} consecutive events`));
      for(const item of group) row.append(node("small",`${localTime(item.utc)} · ${item.origin} · ${item.kind} · #${item.id}`));
      return row;
    });
    if(events.at(-1)?.id>1) rows.push(button(feedPaging?"Loading older events…":"Load older events",async()=>{
      feedPaging=true; paintFeed();
      try { archivedEvents=[...archivedEvents,...await api("events?before="+events.at(-1).id)]; }
      finally { feedPaging=false; paintFeed(); }
    },"subtle",feedPaging));
  } else if (feedTab === "journal") {
    rows = simulation.creations.filter(x => x.kind === "reflect").map(item => {
      const row = node("article", undefined, "feed-record");
      const eventUtc = simulation.events.find(event => event.id === Number(item.updated_event))?.utc;
      const recordedAt = item.recorded_at || item.updated_at || eventUtc;
      const open = button(item.title, async () => {
        const full = await api(`creations/${encodeURIComponent(item.id)}`);
        const fullEventUtc = simulation.events.find(event => event.id === Number(full.updated_event || full.event_id))?.utc;
        openReading("JOURNAL", full.title, full.body,
          `${fullEventUtc ? localTime(fullEventUtc) + " · " : ""}Event ${full.event_id}`);
      }, "linklike");
      row.append(open, node("small", `${localTime(recordedAt)} · Journal · Event ${item.updated_event}`));
      if (item.excerpt) row.append(muted(item.excerpt));
      return row;
    });
    if (!rows.length) rows.push(muted("No journal entries in the current page. Open library to browse the complete archive."));
  } else {
    if (!decisionPending && Date.now() - decisionFetched > 5000) {
      decisionPending = true;
      const revision = viewRevision;
      api("decision-diagnostics").then(result => {
        if (revision === viewRevision) decisionRows = result;
      }).catch(() => {
        if (revision === viewRevision) decisionRows = {unavailable: true};
      }).finally(() => {
        decisionPending = false; decisionFetched = Date.now();
        if (revision === viewRevision) paintFeed();
      });
    }
    if (decisionRows === null) rows.push(muted("Loading decision diagnostics…"));
    else if (decisionRows.unavailable) rows.push(muted("Decision diagnostics unavailable for this session."));
    else if (!decisionRows.enabled) rows.push(muted("Decision recording is disabled. Diagnostics are unavailable."));
    else if (!decisionRows.records?.length) rows.push(muted("No decision diagnostics recorded."));
    else rows = decisionRows.records.slice().reverse().map(record => {
      const attempt=record.attempts?.at(-1);
      const row=node("article",undefined,"feed-record");
      row.append(node("p", attempt?.selected_action || "Decision diagnostic"),
        node("small", `${localTime(record.utc)} · ${record.outcome || "Outcome unavailable"} · ${record.place || "Location unavailable"}`));
      return row;
    });
  }
  // Do not remount expanded entries, move focus or reset scroll on unchanged polls.
  const nextSignature = JSON.stringify([feedTab, events, simulation.creations, decisionRows, feedPaging]);
  if (feedSignature !== nextSignature) {
    const expanded = new Set([...host.querySelectorAll("details[open]")].map(e => e.dataset.event));
    rows.forEach(row => { if (row.dataset.event && expanded.has(row.dataset.event)) row.open = true; });
    host.replaceChildren(...rows);
    feedSignature = nextSignature;
  }
  host.scrollTop = feedFollowing ? 0 : oldTop;
  feedScroll[feedTab]=host.scrollTop;
  const latest=events[0]?.id || 0;
  $("new-events").hidden=feedFollowing || latest <= feedSeen;
  if (feedFollowing) feedSeen=Math.max(feedSeen,latest);
}
function resetFeed() {
  decisionRows = null; decisionFetched = 0; feedSignature = undefined;
  $("feed-content").replaceChildren();
  const permitted = ["observer", "admin"].includes(mode) && client?.archive !== false;
  for (const id of ["feed-exports", "open-library"]) $(id).hidden = !permitted;
  $("feed-exports").hidden = true;
  $("feed-export-menu").disabled = !permitted;
  document.querySelectorAll("[data-feed]").forEach(button => button.disabled = !permitted);
}
function chooseFeed(name) {
  feedScroll[feedTab]=$("feed-content").scrollTop;
  const restoredPosition = feedScroll[name] || 0;
  feedTab=name;
  document.querySelectorAll("[data-feed]").forEach(b => {
    if (b.dataset.feed === name) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  if (name === "decisions") { decisionRows=null; decisionFetched=0; }
  paintFeed();
  $("feed-content").scrollTop=restoredPosition;
  feedScroll[feedTab]=restoredPosition;
}
async function downloadFile(path, filename) {
  const file = await api(path, undefined, true, true);
  const url = URL.createObjectURL(file);
  const link = node("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

async function showDecisionDiagnostics() {
  const result = await api("decision-diagnostics");
  const lines = result.records.map(row => {
    const attempt = row.attempts.at(-1);
    const details = [row.model, row.place, attempt?.selected_action, row.outcome,
      attempt && attempt.latency_ms + " ms", row.event_id && "Event " + row.event_id];
    return localTime(row.utc) + " · " + details.filter(Boolean).join(" · ");
  });
  openReading("DIAGNOSTICS", "Recent decisions", lines.join("\n\n") || "No decision diagnostics have been recorded.",
    (result.enabled ? "Recording on" : "Recording off") + " · " + result.dropped + " records dropped");
}

function showEvents() {
  const events = [...new Map([...simulation.events, ...archivedEvents].map(e => [e.id, e])).values()]
    .sort((a, b) => b.id - a.id);
  const children = [title("World events"), group(
    button("Export inhabitant actions (CSV)", () => downloadFile("events/export", "yggdrasil-actions.csv")),
    button("Decision diagnostics", showDecisionDiagnostics),
    button("Export decision diagnostics (JSONL)", () =>
      downloadFile("decision-diagnostics/export", "yggdrasil-decision-diagnostics.jsonl"))),
    eventList(events)];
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
const steward = createStewardship({node, append, button, api, report: toast});
function showStewardship() {
  if (!$("panel").contains(steward.root)) render(steward.root);
  run(() => steward.update());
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
    openReading(reading.subject.toUpperCase(), reading.title, reading.body, [reading.provenance, reading.license].filter(Boolean).join(" · "));
  } else paintPanel();
}
function showObject() {
  if (selection?.type === "world-item") {
    const item = simulation.world_items.find(value => value.id === selection.key);
    render(item ? title(item.title) : title("That object has moved"),
      muted(item ? `Placed in the world at ${item.x}, ${item.y} · ${item.kind.replaceAll("_", " ")}` : "Select a visible object."));
    return;
  }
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
    if (object.actions.includes("stock")) controls.push(button("Inspect materials", () => useObject(key, "stock")));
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
    if (objectResult?.stock) parts.push(list(objectResult.stock.filter(row => row.quantity > 0), row =>
      append(node("li", undefined, "item"), node("strong", row.name), node("small", row.quantity + " " + row.unit)),
    "The shelves are empty."));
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
    ["mail", "Read and send letters"], ["foundry", "Give Foundry materials"],
    ["lab", "Run disposable Test Lab experiments"]]) {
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

function skyControls() {
  const previous = document.getElementById("sky-settings");
  const control = node("section");
  const form = node("form", undefined, "fields");
  form.id = "sky-settings";
  const sky = simulation.sky;
  const chooser = node("select");
  chooser.name = "mode";
  for (const [key, label] of [["independent", "Independent weather"], ["manual", "Manual experiment"],
    ["shared", "Shared Sky"]]) {
    const option = node("option", label);
    option.value = key;
    option.disabled = key === "shared" && !simulation.sky_reference_configured;
    chooser.append(option);
  }
  chooser.value = sky.mode;
  const speed = field("Simulation speed", "speed", simulation.config.sky_speed ?? 1);
  speed.lastChild.min = 1; speed.lastChild.max = 120;
  const presets = simulation.sky_manual;
  const inputs = [
    ["Temperature °C", "temperature_c", 14, -100, 70], ["Rain mm", "rain_mm", 0, 0, 1000],
    ["Snow cm", "snow_cm", 0, 0, 300], ["Cloud cover %", "cloud_pct", 20, 0, 100],
    ["Wind km/h", "wind_kmh", 8, 0, 500], ["Wind heading °", "wind_degrees", 0, 0, 360],
    ["Visibility m", "visibility_m", 30000, 0, 200000],
  ].map(([label, name, fallback, min, max]) => {
    const wrapper = field(label, name, presets[name] ?? fallback);
    wrapper.lastChild.min = min;
    wrapper.lastChild.max = max;
    wrapper.lastChild.step = "any";
    return wrapper;
  });
  const manual = append(node("div", undefined, "grid-fields"), ...inputs);
  const update = () => { manual.hidden = chooser.value !== "manual"; speed.hidden = chooser.value === "shared"; };
  chooser.addEventListener("change", update);
  const apply = node("button", "Apply sky settings");
  apply.type = "submit";
  form.append(append(node("label", "Weather mode"), chooser), speed, manual, apply);
  if (previous?.dataset.modified) {
    for (const [name, value] of new FormData(previous)) if (form.elements[name]) form.elements[name].value = value;
    form.dataset.modified = "yes";
  }
  update();
  form.addEventListener("input", () => { form.dataset.modified = "yes"; });
  form.addEventListener("submit", event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    const manualValues = Object.fromEntries(inputs.map(wrapper => [wrapper.lastChild.name, Number(data[wrapper.lastChild.name])]));
    manualValues.code = manualValues.snow_cm > 0 ? 71 : manualValues.rain_mm > 0 ? 61 : manualValues.visibility_m < 1000 ?
      45 : manualValues.cloud_pct > 85 ? 3 : manualValues.cloud_pct > 25 ? 2 : 0;
    delete form.dataset.modified;
    run(async () => { await post("admin/sky", {mode: data.mode, speed: Number(data.speed), manual: manualValues});
      toast("Sky settings saved."); }, apply);
  });
  control.append(title("Shared Sky"), muted(simulation.sky_reference_configured ? "Private weather reference available."
    : "Shared Sky needs a private weather reference. Independent and manual weather work offline."), form);
  return control;
}

async function loadResearch() {
  if (researchPending || client?.transport === "private" ||
      !(mode === "admin" || (mode === "observer" && tab === "research"))) return;
  const revision = viewRevision;
  researchPending = true;
  try {
    const report = await api("internet-archive");
    if (revision === viewRevision) {
      researchReport = report;
      paintPanel();
    }
  } finally {
    researchPending = false;
  }
}

setInterval(() => { if (!stopped && simulation && tab === "research") run(loadResearch); }, 4500);

function showAdmin() {
  const {config, status, backups} = simulation;
  const controls = group(
    button(status.paused ? "Resume" : "Pause", () => post("admin/" + (status.paused ? "resume" : "pause")), "primary"),
    button("Single step", () => post("admin/step"), "", !status.paused || status.busy || status.step_pending),
    button("Export complete resident history (XLSX)", () => downloadFile("history/export", "yggdrasil-resident-history.xlsx")),
    button(simulation.decision_diagnostics.enabled ? "Turn off decision diagnostics" : "Record decision diagnostics",
      () => post("admin/decision-diagnostics", {enabled: !simulation.decision_diagnostics.enabled})));
  if (!simulation.world_manager) {
    controls.append(button("Save snapshot", async () => { const result = await post("admin/backup"); toast("Saved " + result.id); }));
  }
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
    ["Retries", "retries", 0, 2], ["Reply grace (real seconds)", "reply_grace", 10, 300], ["Context tokens", "context", 4096, 65536], ["Output tokens", "tokens", 192, 1600]];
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
  children.push(title("Prospective memory"),
    muted("Optional recall of resident-authored intentions. Existing journals are not converted into commitments."),
    button(config.prospective_memory ? "Disable prospective memory" : "Enable prospective memory", async () => {
      await post("admin/configure", {prospective_memory: !config.prospective_memory});
      toast(config.prospective_memory ? "Prospective memory disabled." : "Prospective memory enabled.");
    }));
  const system = append(node("section", undefined, "system-info"), title("System information"),
    node("p", "Application version: " + (buildInfo?.version ?? "Unavailable")),
    append(node("p", "Source revision: "), node("code", buildInfo?.source_revision ?? "Unavailable")),
    muted("Build identity source: " + (buildInfo?.identity_source ?? "Checking")));
  children.push(system);
  const residentComputing = node("a", "Open resident computing");
  residentComputing.href = "/resident-computing/";
  residentComputing.className = "button-link";
  children.push(title("Ginnungagap"),
    muted("Inspect running worlds and resident-authored computing projects. This opens a separate Administrator workspace."),
    residentComputing);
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
  children.push(skyControls());
  if (researchReport) {
    const enabled = researchReport.enabled;
    children.push(title("Internet Archive"), muted(enabled ? "Read-only online discovery is enabled." : "Online discovery is disabled."),
      button(enabled ? "Disable online discovery" : "Enable online discovery", async () => {
        await post("admin/archive-access", {enabled: !enabled});
        await loadResearch();
      }),
      button(researchReport.archive_only ? "Offer local books alongside online discovery" : "Use Internet Archive only while online", async () => {
        await post("admin/library-access", {archive_only: !researchReport.archive_only});
        await loadResearch();
      }));
  }
  children.push(deviceControls());
  if (!simulation.world_manager && backups.length) {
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
  if (simulation?.world_runtime && fresh.world_runtime !== simulation.world_runtime) {
    if (mode === "admin") sessionStorage.setItem("world-manager-reload", "The running world changed.");
    location.reload();
    return;
  }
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
  paintFeed();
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

document.querySelectorAll("[data-feed]").forEach(item => item.addEventListener("click", () => chooseFeed(item.dataset.feed)));
$("feed-follow").addEventListener("click", () => {
  feedFollowing=!feedFollowing;
  $("feed-follow").setAttribute("aria-pressed",String(feedFollowing));
  $("feed-follow").textContent=feedFollowing ? "Following" : "Follow latest";
  if (feedFollowing && simulation) { feedSeen=Math.max(feedSeen,...simulation.events.map(e=>e.id),0); paintFeed(); }
});
$("feed-content").addEventListener("scroll", () => {
  if ($("feed-content").scrollTop < 36) {
    feedFollowing=true; $("feed-follow").setAttribute("aria-pressed","true"); $("feed-follow").textContent="Following";
  } else { feedFollowing=false; $("feed-follow").setAttribute("aria-pressed","false"); $("feed-follow").textContent="Follow latest"; }
});
$("new-events").addEventListener("click", () => { feedFollowing=true; paintFeed(); });
$("open-library").addEventListener("click", () => {
  $("world-layout").dataset.mobileView = "workspace";
  document.querySelectorAll("[data-mobile-view]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mobileView === "workspace")));
  changeTab("archive");
});
$("feed-export-menu").addEventListener("click", () => { const box=$("feed-exports"); box.hidden=!box.hidden; });
$("feed-exports").replaceChildren(
  button("Inhabitant actions CSV",()=>downloadFile("events/export","yggdrasil-actions.csv")),
  button("Decision diagnostics",showDecisionDiagnostics),
  button("Decision diagnostics JSONL",()=>downloadFile("decision-diagnostics/export","yggdrasil-decision-diagnostics.jsonl")));
document.querySelectorAll("[data-mobile-view]").forEach(item => item.addEventListener("click", () => {
  $("world-layout").dataset.mobileView = item.dataset.mobileView;
  document.querySelectorAll("[data-mobile-view]").forEach(button => button.setAttribute("aria-pressed", String(button === item)));
}));
document.querySelectorAll("[data-inspector]").forEach(item => item.addEventListener("click", () => {
  inspectorTab=item.dataset.inspector;
  document.querySelectorAll("[data-inspector]").forEach(b => {
    if (b === item) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  changeTab(inspectorTab==="place" ? "object" : inspectorTab==="sky" ? "sky" : "resident");
}));
document.querySelectorAll("[data-mode]").forEach(item =>
  item.addEventListener("click", () => {
    $("world-layout").dataset.mobileView = "workspace";
    document.querySelectorAll("[data-mobile-view]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mobileView === "workspace")));
    run(() => changeMode(item.dataset.mode), item);
  }));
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
paintMode(resumedWorldManager ? "admin" : "observer");
if (resumedWorldManager) {
  changeTab("world-manager");
  toast(resumedWorldManager);
}
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
poll();
