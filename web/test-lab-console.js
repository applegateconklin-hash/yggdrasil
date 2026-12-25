// Standalone Test Lab console. Run history and editable drafts are separate state.
const SWITCHES = ["memory", "working", "procedural", "curiosity", "interests", "intentions", "learning"];
const ACTIVE = new Set(["starting", "running", "paused"]);
const STATUS_LABEL = {COMPLETE: "Complete", BLOCKED: "Blocked", FAILED: "Failed", CANCELLED: "Cancelled",
  INTERRUPTED: "Interrupted", running: "Running", paused: "Paused", starting: "Starting"};
const blankArm = (name, memory = false) => ({name, opportunities: true, habituation: false, journal_limit: null,
  correspondence: "home_terminal",
  cognitive: Object.fromEntries(SWITCHES.map(key => [key, key === "memory" && memory]))});
const initial = () => ({name: "Memory comparison", model: "qwen3.8:27b", device: "cpu", cpu_threads: 8,
  context: 4096, tokens: 640, temperature: .65, thinking: false, decisions: 50,
  fixture: "journals", speed: "fast", arms: [blankArm("Memory off"), blankArm("Memory on", true)]});

const node = (tag, text, cls) => {
  const item = document.createElement(tag);
  if (text !== undefined && text !== null) item.textContent = text;
  if (cls) item.className = cls;
  return item;
};
const button = (text, action, cls = "") => {
  const item = node("button", text, cls); item.type = "button";
  item.addEventListener("click", async () => {
    item.disabled = true;
    try { await action(); } catch (error) { console.error(error);
      item.dispatchEvent(new CustomEvent("testlaberror", {bubbles: true, detail: error.message || String(error)})); }
    finally { item.disabled = false; }
  });
  return item;
};
const field = (labelText, control, hint) => {
  const label = node("label", undefined, "console-field");
  label.append(node("span", labelText), control);
  if (hint) label.append(node("small", hint));
  return label;
};
const textInput = (name, value, type = "text") => {
  const input = node("input"); input.name = name; input.type = type; input.value = value ?? "";
  return input;
};
const selectInput = (name, choices, value) => {
  const input = node("select"); input.name = name;
  for (const [key, label] of choices) { const opt = node("option", label); opt.value = key; input.append(opt); }
  input.value = String(value); return input;
};
const formatNum = value => Number.isFinite(value) ? new Intl.NumberFormat(undefined, {maximumFractionDigits: 1}).format(value) : "Unavailable";
const seconds = value => Number.isFinite(value) ? `${formatNum(value)} s` : "Unavailable";
const isNum = value => typeof value === "number" && Number.isFinite(value);
const currentZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "Local time zone unknown";
const localInputValue = value => {
  if (!value) return "";
  const date = new Date(value); if (Number.isNaN(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};
const encodeBase64 = buffer => {
  const bytes = new Uint8Array(buffer); let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000)
    binary += String.fromCharCode(...bytes.subarray(offset, Math.min(offset + 0x8000, bytes.length)));
  return btoa(binary);
};

function recordedDate(value) {
  if (typeof value !== "string") return {label: "Timestamp unavailable", title: "Timestamp unavailable"};
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return {label: `Timestamp unavailable · ${value}`, title: value};
  // Run creation timestamps are written as aware ISO datetimes. Unmarked legacy
  // values are shown raw because their source timezone cannot be established.
  if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(value))
    return {label: `${value} · time zone unverified`, title: `Raw stored value: ${value}`};
  const formatter = new Intl.DateTimeFormat(undefined, {month: "short", day: "numeric", hour: "numeric",
    minute: "2-digit", timeZoneName: "short"});
  const sourceZone = /Z$/i.test(value) || /[+-]00:?00$/i.test(value) ? "UTC" : "explicit source offset";
  return {label: formatter.format(parsed), title: `${sourceZone} timestamp ${value}; displayed in ${currentZone()}`};
}

export function createTestLabConsole({api, report, onNavigate}) {
  const root = node("section", undefined, "test-lab-console");
  let configs = [], runs = [], caps, runId, statusData, currentTab = "overview";
  let draftId, draft = initial(), savedDraft = JSON.stringify(draft), readiness;
  let armForActivity = 1, afterEvent = 0, followLatest = true, activityRows = [];
  let polling = false, refreshError = "", tabNodes = {}, viewNodes = {}, draftForm, advancedOpen = false;

  const changed = () => JSON.stringify(draft) !== savedDraft;
  const selectedRun = () => runs.find(run => run.id === runId);
  const statusOf = run => run?.status ?? (runId === run?.id ? statusData : undefined);
  const runConfig = () => statusData?.config ?? selectedRun()?.status?.config;
  const selectedRunName = () => {
    const s = statusData ?? selectedRun()?.status;
    return s?.config?.name || configs.find(c => c.id === selectedRun()?.config_id)?.name || "Recorded experiment";
  };
  const runState = state => STATUS_LABEL[state] || (state ? String(state) : "State unavailable");
  const isActive = () => ACTIVE.has(statusData?.state);
  const currentConfig = () => draft;

  function setMessage(text, kind = "info") {
    const slot = root.querySelector(".console-message");
    if (!slot) { report?.(text, kind); return; }
    slot.hidden = !text; slot.textContent = text || ""; slot.dataset.kind = kind;
  }
  function getStatusClass(state) {
    if (state === "running" || state === "starting") return "running";
    if (state === "COMPLETE") return "complete";
    if (state === "BLOCKED") return "blocked";
    if (state === "FAILED" || state === "ERROR") return "failed";
    return "neutral";
  }

  function frame() {
    root.replaceChildren();
    const mobileRun = node("div", undefined, "mobile-run-select");
    mobileRun.append(node("label", "Selected run", "sr-only"));
    const mobileSelect = selectInput("mobile-run", [], ""); mobileSelect.setAttribute("aria-label", "Select recorded run");
    mobileRun.append(mobileSelect);
    const rail = node("aside", undefined, "run-rail"); rail.setAttribute("aria-label", "Saved configurations and recent runs");
    const configSection = node("section", undefined, "rail-section"); configSection.append(node("h2", "Saved configurations"));
    const configList = node("div", undefined, "rail-list config-list"); configList.dataset.list = "configs";
    configSection.append(configList, button("＋ New configuration", () => newDraft(), "rail-new"));
    const runSection = node("section", undefined, "rail-section"); runSection.append(node("h2", "Recent runs"));
    const runList = node("div", undefined, "rail-list run-list"); runList.dataset.list = "runs";
    runSection.append(runList);
    const note = node("p", undefined, "rail-note"); note.append(node("strong", "Isolated experiments"),
      node("span", "Disposable fixtures and evidence"));
    rail.append(configSection, runSection, note);
    const workspace = node("section", undefined, "console-workspace");
    const top = node("div", undefined, "workspace-heading");
    const heading = node("div"); heading.dataset.role = "workspace-heading";
    const configureButton = button("Configure experiment", () => openConfigure(), "secondary");
    configureButton.dataset.role = "configure-shortcut";
    top.append(heading, configureButton); workspace.append(top);
    const nav = node("nav", undefined, "workspace-tabs"); nav.setAttribute("aria-label", "Experiment workspace");
    for (const [key, label] of [["overview", "Overview"], ["configure", "Configure"],
      ["activity", "Activity"], ["evidence", "Evidence"]]) {
      const tab = button(label, () => showTab(key), "tab-button");
      tab.setAttribute("aria-current", "false"); tab.dataset.tab = key; tabNodes[key] = tab; nav.append(tab);
      const panel = node("section", undefined, `workspace-view view-${key}`); panel.dataset.view = key;
      panel.setAttribute("role", "tabpanel"); panel.hidden = key !== currentTab;
      viewNodes[key] = panel;
    }
    workspace.append(nav);
    const liveAction = node("div", undefined, "active-run-bar"); liveAction.dataset.role = "active-run-bar";
    workspace.append(liveAction);
    const views = node("div", undefined, "views-container");
    for (const key of ["overview", "configure", "activity", "evidence"]) views.append(viewNodes[key]);
    workspace.append(views);
    root.append(mobileRun, rail, workspace);
    root.addEventListener("testlaberror", event => setMessage(event.detail || "The Test Lab request failed.", "warning"));
    mobileSelect.addEventListener("change", () => { if (mobileSelect.value) selectRun(mobileSelect.value); });
    renderRail(); renderHeading(); renderActiveBar(); renderOverview(true); renderActivity(true); renderEvidence(true);
    renderConfigure(true); syncTabs();
  }

  function renderRail() {
    const configsBox = root.querySelector('[data-list="configs"]');
    const runsBox = root.querySelector('[data-list="runs"]');
    if (!configsBox || !runsBox) return;
    const activeConfigEl = document.activeElement;
    const focusedConfig = activeConfigEl?.dataset?.configId;
    const focusedRun = activeConfigEl?.dataset?.runId;
    configsBox.replaceChildren();
    if (!configs.length) configsBox.append(node("p", "No saved configurations yet.", "empty-note"));
    for (const cfg of configs) {
      const row = node("div", undefined, "rail-config-row");
      const pick = button(cfg.name, () => loadConfig(cfg.id), "rail-item config-item");
      pick.dataset.configId = cfg.id; pick.setAttribute("aria-current", cfg.id === draftId ? "true" : "false");
      row.append(pick);
      if (cfg.id === draftId && changed()) row.append(node("span", "Draft · unsaved", "draft-mark"));
      if (cfg.id === draftId && !changed()) row.append(node("span", "Editable configuration", "draft-mark"));
      if (caps?.can_start_gpu) {
        const menu = node("details", undefined, "row-menu config-menu");
        const summary = node("summary", "More"); summary.setAttribute("aria-label", `More actions for saved configuration ${cfg.name}, ${cfg.id.slice(0, 8)}`);
        const menuBox = node("div", undefined, "row-menu-popover");
        menuBox.append(button("Delete configuration…", () => deleteConfig(cfg.id), "menu-danger"));
        menu.append(summary, menuBox); row.append(menu);
      }
      configsBox.append(row);
    }
    runsBox.replaceChildren();
    if (!runs.length) runsBox.append(node("p", "No recorded runs yet.", "empty-note"));
    for (const run of runs.slice(0, 30)) {
      const row = node("div", undefined, "rail-run-row"); row.dataset.runRow = run.id;
      row.classList.toggle("selected", run.id === runId);
      const pick = button("", () => selectRun(run.id), "rail-item run-item");
      pick.dataset.runId = run.id; pick.setAttribute("aria-current", run.id === runId ? "true" : "false");
      const name = node("span", run.status?.config?.name || configs.find(c => c.id === run.config_id)?.name || "Experiment", "run-name");
      const badge = node("span", runState(run.status?.state), `status-badge status-${getStatusClass(run.status?.state)}`);
      badge.dataset.role = "run-badge";
      const date = recordedDate(run.created);
      const time = node("time", date.label, "run-time"); time.title = date.title; time.dateTime = run.created;
      const ident = node("span", run.id.slice(0, 8), "run-short-id"); ident.title = `Run ID: ${run.id}`;
      const topLine = node("span", undefined, "run-item-top"); topLine.append(name, badge);
      const bottom = node("span", undefined, "run-item-bottom"); bottom.append(time, ident);
      pick.append(topLine, bottom);
      const menu = node("details", undefined, "row-menu");
      const summary = node("summary", "More"); summary.setAttribute("aria-label", `More actions for run ${run.id.slice(0, 8)}`);
      const menuBox = node("div", undefined, "row-menu-popover");
      if (!ACTIVE.has(run.status?.state)) menuBox.append(button("Delete run…", () => deleteRun(run.id), "menu-danger"));
      else menuBox.append(node("span", "Active runs cannot be deleted.", "empty-note"));
      menu.append(summary, menuBox); row.append(pick, menu); runsBox.append(row);
    }
    const mobile = root.querySelector('[name="mobile-run"]');
    if (mobile) {
      const options = [["", "Choose a recorded run"], ...runs.map(run => [run.id,
        `${run.status?.config?.name || "Experiment"} · ${runState(run.status?.state)} · ${run.id.slice(0, 8)}`])];
      const current = mobile.value || runId || "";
      mobile.replaceChildren(...options.map(([value, label]) => { const opt = node("option", label); opt.value = value; return opt; }));
      mobile.value = current;
    }
    if (focusedConfig) configsBox.querySelector(`[data-config-id="${CSS.escape(focusedConfig)}"]`)?.focus({preventScroll: true});
    if (focusedRun) runsBox.querySelector(`[data-run-id="${CSS.escape(focusedRun)}"]`)?.focus({preventScroll: true});
  }

  function updateRailRun(run) {
    const item = root.querySelector(`[data-run-row="${CSS.escape(run.id)}"]`);
    if (!item) return;
    const badge = item.querySelector('[data-role="run-badge"]');
    if (badge) { badge.textContent = runState(run.status?.state); badge.className = `status-badge status-${getStatusClass(run.status?.state)}`; }
    item.classList.toggle("selected", run.id === runId);
  }

  function renderHeading() {
    const target = root.querySelector('[data-role="workspace-heading"]'); if (!target) return;
    const label = {overview: "Overview", configure: "Configure experiment", activity: "Activity", evidence: "Evidence"}[currentTab];
    const title = currentTab === "configure" ? (draft.name || "Untitled experiment") : (runId ? selectedRunName() : "WATCHTOWER Test Lab");
    target.replaceChildren(node("p", currentTab === "configure" ? (draftId ? "EDITABLE CONFIGURATION" : "NEW DRAFT") :
      (runId ? "SELECTED RUN · RECORDED SNAPSHOT" : "ISOLATED EXPERIMENTS"), "eyebrow"), node("h1", title), node("p",
      currentTab === "configure" ? (changed() ? "Draft · unsaved changes" : "Draft · saved configuration") :
        (runId ? `Run workspace · ${label}` : "Disposable fixtures and evidence; resident worlds are not loaded."), "workspace-subtitle"));
    const configure = root.querySelector('[data-role="configure-shortcut"]');
    configure.hidden = currentTab === "configure";
    configure.disabled = !runId && !draft;
  }

  function renderActiveBar() {
    const bar = root.querySelector('[data-role="active-run-bar"]'); if (!bar) return;
    bar.replaceChildren();
    if (!runId || !statusData || !ACTIVE.has(statusData.state)) { bar.hidden = true; return; }
    bar.hidden = false;
    const state = statusData.state;
    const left = node("div", undefined, "active-run-state");
    left.append(node("span", runState(state), `status-badge status-${getStatusClass(state)}`),
      node("span", `Run ${runId}`, "active-run-id"));
    bar.append(left);
    if (ACTIVE.has(state)) {
      const actions = node("div", undefined, "active-run-actions");
      if (state === "paused") actions.append(button("Resume", () => command("resume"), "secondary"));
      else actions.append(button("Pause", () => command("pause"), "secondary"));
      actions.append(button("Stop run", () => command("cancel"), "danger"),
        button("Emergency stop", () => command("emergency-stop"), "danger-outline"));
      bar.append(actions);
    }
  }

  function syncTabs() {
    for (const [key, tab] of Object.entries(tabNodes)) {
      tab.setAttribute("aria-current", key === currentTab ? "page" : "false");
      viewNodes[key].hidden = key !== currentTab;
    }
    renderHeading();
    if (currentTab === "overview") renderOverview(true);
    if (currentTab === "configure") renderConfigure(true);
    if (currentTab === "activity") renderActivity(true);
    if (currentTab === "evidence") renderEvidence(true);
  }
  function showTab(tab) { currentTab = tab; syncTabs(); }

  function blockerInfo(status) {
    const error = status?.error || "";
    if (/forecast.{0,80}(window|restoration)|window.{0,80}forecast/i.test(error)) return {
      title: "GPU forecast exceeds the available window.",
      description: "The measured forecast cannot finish while preserving the 120-second restoration margin.",
      detail: error, forecast: true};
    if (status?.state === "BLOCKED" || status?.state === "FAILED" || status?.state === "INTERRUPTED")
      return {title: error ? runState(status.state) : "The run did not complete.",
        description: error || "The backend recorded no failure explanation.", detail: error};
    if (status?.state === "CANCELLED") return {title: "Run cancelled", description: error || "The owner stopped the run.", detail: error};
    return null;
  }
  function recordConfig(status) { return status?.config; }
  function acceptedProgress(status) {
    const cfg = recordConfig(status);
    if (!cfg || !Array.isArray(cfg.arms) || !isNum(cfg.decisions)) return null;
    if (cfg.sable_bundle_id) {
      const conditions = status.sable_progress || {};
      return {sealed: true, accepted: Object.values(conditions).reduce((sum, item) => sum + (item.accepted || 0), 0),
        target: 96, cfg, conditions};
    }
    const target = cfg.arms.length * cfg.decisions;
    const arms = Array.isArray(status.arms) ? status.arms : [];
    if (arms.some(arm => !isNum(arm.qualified))) return null;
    let accepted = arms.reduce((total, arm) => total + (isNum(arm.qualified) ? arm.qualified : 0), 0);
    const currentIndex = status.current_arm;
    const currentAccepted = isNum(status.completed) ? status.completed : null;
    const hasCurrent = isNum(currentIndex) && currentIndex >= 1 && currentIndex <= cfg.arms.length &&
      currentAccepted !== null && !arms.some(arm => arm.index === currentIndex);
    if (hasCurrent) accepted += currentAccepted;
    const completeSnapshot = arms.length === cfg.arms.length;
    if (!completeSnapshot && !hasCurrent) return null;
    return {accepted, target, arms, cfg, currentIndex, currentAccepted};
  }

  function renderOverview(force = false) {
    const panel = viewNodes.overview; if (!panel) return;
    panel.replaceChildren();
    if (!runId) {
      panel.append(node("div", undefined, "empty-workspace"),);
      const empty = panel.firstChild; empty.append(node("h2", "No run selected"),
        node("p", "Choose a recorded run from the rail, or configure a disposable experiment."),
        button("Configure experiment", () => openConfigure(), "primary")); return;
    }
    const s = statusData ?? selectedRun()?.status;
    if (!s) { panel.append(node("p", "Run status unavailable.", "muted")); return; }
    const configSnapshot = s.config;
    const state = s.state;
    const hero = node("div", undefined, "run-identity");
    const identity = node("div"); identity.append(node("h2", `Run ${runId.slice(0, 8)}`),
      node("p", selectedRunName(), "run-identity-name"),
      node("p", `Recorded configuration snapshot${configSnapshot?.name ? ` · ${configSnapshot.name}` : ""}`, "muted"));
    const badge = node("span", runState(state), `status-badge status-${getStatusClass(state)}`);
    hero.append(identity, badge); panel.append(hero);
    if (configSnapshot?.sable_bundle_id)
      panel.append(node("p", "Sealed model-choice comparison · prepared disposable observations only; no world actions or simulated time are executed.", "muted"));
    if (s.resident_activity) {
      const active = ACTIVE.has(state);
      const activity = node("section", undefined, "activity-summary");
      activity.append(node("strong", active ? (state === "paused" ? "Paused activity" : "Current activity") : "Last recorded activity"),
        node("span", s.resident_activity));
      if (!active && s.ended_utc) activity.append(node("time", `Recorded ${recordedDate(s.ended_utc).label}`));
      panel.append(activity);
    }
    const blocker = blockerInfo(s);
    if (blocker) {
      const box = node("section", undefined, "blocker-banner");
      box.append(node("h3", blocker.title), node("p", blocker.description));
      if (blocker.forecast && (s.exports_available || []).includes("forecast.json")) box.append(button("Inspect forecast", () => {
        showTab("evidence"); root.querySelector('[data-artifact="forecast.json"]')?.focus();
      }, "secondary"));
      const technicalError = node("details", undefined, "technical-error");
      technicalError.append(node("summary", "Technical details"), node("pre", blocker.detail || "No backend error detail was recorded."));
      box.append(technicalError);
      panel.append(box);
    }
    const progress = acceptedProgress(s);
    const progressBox = node("section", undefined, "progress-block");
    progressBox.append(node("h3", "Progress and timing"));
    const metrics = node("div", undefined, "summary-metrics");
    if (progress) {
      const overall = node("article", undefined, "metric-card"); overall.append(node("span", "Overall accepted decisions"),
        node("strong", `${formatNum(progress.accepted)} / ${formatNum(progress.target)}`),
        node("small", progress.sealed ? "96 sealed model-choice requests · invalid responses are reported separately" :
          `${progress.cfg.arms.length} arms × ${progress.cfg.decisions} decisions · recorded target`));
      const bar = node("progress"); bar.max = progress.target; bar.value = Math.min(progress.accepted, progress.target);
      bar.setAttribute("aria-label", `Overall accepted decisions: ${progress.accepted} of ${progress.target}`); overall.append(bar); metrics.append(overall);
    } else metrics.append(metric("Overall accepted decisions", "Unavailable", "Recorded target unavailable"));
    metrics.append(metric("Wall time", seconds(s.wall_seconds), "Recorded elapsed time"),
      metric("Simulated time", progress?.sealed ? "Not applicable" : seconds(s.simulated_seconds),
        progress?.sealed ? "Prepared observations; simulation was not advanced" : "Recorded simulated time"));
    progressBox.append(metrics);
    if (s.journal_policy) {
      const policy = s.journal_policy;
      progressBox.append(node("p", policy.limit === null ? "Current journal allowance: Unlimited" :
        `Current journal allowance: ${policy.used}/${policy.limit} completed · ${policy.remaining} remaining` +
        (policy.remaining === 0 ? (policy.limit === 0 ? " · unavailable while allowance is zero" :
          ` · next eligible world time ${isNum(policy.next_tick) ? `T+${formatNum(policy.next_tick)} s` : "unknown"}`) : "") +
        ` · blocked opportunities ${s.blocked_journal_opportunities ?? 0}`, "muted"));
    }
    if (progress) {
      const armGrid = node("div", undefined, "arm-progress-grid");
      for (let index = 0; index < progress.cfg.arms.length; index++) {
        if (progress.sealed) {
          const key = index === 0 ? "existing_order" : "neutral_order";
          const item = progress.conditions[key] || {responses: 0, accepted: 0, invalid: 0};
          const card = node("article", undefined, "arm-progress");
          card.append(node("strong", `Arm ${index + 1} · ${progress.cfg.arms[index].name}`),
            node("p", `${item.responses} / 48 requests · ${item.accepted} valid choices · ${item.invalid} invalid`));
          const bar = node("progress"); bar.max = 48; bar.value = Math.min(item.responses, 48);
          bar.setAttribute("aria-label", `${progress.cfg.arms[index].name}: ${item.responses} of 48 requests`);
          card.append(bar); armGrid.append(card); continue;
        }
        const finished = progress.arms.find(arm => arm.index === index + 1);
        const live = ACTIVE.has(state) && progress.currentIndex === index + 1 && !finished;
        const currentKnown = isNum(progress.currentIndex) && index + 1 === progress.currentIndex &&
          isNum(progress.currentAccepted) && !finished;
        let count = finished && isNum(finished.qualified) ? finished.qualified : currentKnown ? progress.currentAccepted :
          (isNum(progress.currentIndex) && index + 1 > progress.currentIndex) || state === "COMPLETE" ? 0 : null;
        const card = node("article", undefined, "arm-progress");
        card.append(node("div", undefined, "arm-progress-heading"));
        card.firstChild.append(node("strong", `Arm ${index + 1} · ${progress.cfg.arms[index].name || "Unnamed arm"}`),
          node("span", finished ? "Recorded" : live ? "Current arm" : currentKnown ? "Last active arm" :
            isNum(progress.currentIndex) && index + 1 > progress.currentIndex ? "Not started" :
              state === "COMPLETE" ? "Complete" : "Unavailable"));
        card.append(node("p", count === null ? `Unavailable / ${progress.cfg.decisions} accepted decisions` :
          `${formatNum(count)} / ${formatNum(progress.cfg.decisions)} accepted decisions`));
        if (finished?.journal_policy) {
          const policy = finished.journal_policy;
          const next = policy.remaining === 0 ? (policy.limit === 0 ? " · no next eligible time at zero allowance" :
            isNum(policy.next_tick) ? ` · next at world T+${formatNum(policy.next_tick)} s` : " · next time unknown") : "";
          card.append(node("small", `Journals: ${policy.limit == null ? "Unlimited" :
            `${policy.used}/${policy.limit} completed`}${next} · blocked opportunities ${finished.blocked_journal_opportunities?.length ?? 0}`));
        }
        if (count !== null) { const p = node("progress"); p.max = progress.cfg.decisions; p.value = Math.min(count, progress.cfg.decisions);
          p.setAttribute("aria-label", `Arm ${index + 1}: ${count} of ${progress.cfg.decisions} accepted decisions`); card.append(p); }
        armGrid.append(card);
      }
      progressBox.append(armGrid);
    }
    panel.append(progressBox);
    const compare = node("section", undefined, "comparison-section"); compare.append(node("h3", "Arm comparison"));
    const armResults = Array.isArray(s.arms) ? s.arms : [];
    if (!armResults.length) compare.append(node("p", ACTIVE.has(state) ? "No accepted arm results yet." :
      "The run ended before comparison results were produced.", "empty-note"));
    else compare.append(makeComparison(armResults));
    panel.append(compare);
    if (s.sable_result?.paired_category_effects) {
      const section = node("section", undefined, "comparison-section");
      section.append(node("h3", "Paired action-category effects"),
        node("p", `Neutral minus existing order · ${s.sable_result.paired_category_effects.complete_pairs} complete pairs · ` +
          `${s.sable_result.paired_category_effects.seed_cluster_count} independent seed clusters`, "muted"));
      const table = node("table", undefined, "comparison-table");
      const head = node("thead"), row = node("tr");
      for (const label of ["Category", "Risk difference (percentage points)", "95% percentile interval"]) row.append(node("th", label));
      head.append(row); table.append(head); const body = node("tbody");
      for (const [name, values] of Object.entries(s.sable_result.paired_category_effects.overall || {})) {
        const line = node("tr"); line.append(node("th", name),
          node("td", isNum(values.risk_difference_percentage_points) ? formatNum(values.risk_difference_percentage_points) : "Unavailable"),
          node("td", Array.isArray(values.percentile_95_ci_percentage_points) ? values.percentile_95_ci_percentage_points.map(formatNum).join(" to ") : "Unavailable"));
        body.append(line);
      }
      table.append(body); section.append(table); panel.append(section);
    }
    const resourceDetails = node("details", undefined, "resource-details");
    resourceDetails.append(node("summary", "Reported resources"));
    const resourceRows = node("div", undefined, "resource-row");
    const resources = s.resources;
    for (const [key, label, suffix] of [["cpu_percent", "CPU", "%"], ["ram_percent", "RAM", "%"],
      ["gpu_percent", "GPU", "%"], ["vram_used_mib", "VRAM", " MiB"]]) {
      const value = resources && isNum(resources[key]) ? `${formatNum(resources[key])}${suffix}` : "Unavailable";
      resourceRows.append(metric(label, value));
    }
    resourceDetails.append(resourceRows, node("p", resources?.sampled_utc ? `Sampled ${resources.sampled_utc}` :
      "Sample time unavailable.", "muted")); panel.append(resourceDetails);
    const tech = node("details", undefined, "technical-details"); tech.append(node("summary", "Recorded status and provenance"));
    const table = node("dl", undefined, "technical-list");
    for (const [label, value] of [["Full run ID", runId], ["Run configuration ID", selectedRun()?.config_id || "Unavailable"],
      ["Source SHA-256", s.source_sha256 || "Unavailable"], ["Fixture SHA-256", s.fixture_sha256 || "Unavailable"],
      ["Configuration SHA-256", s.config_sha256 || "Unavailable"], ["Model digest", s.model_digest || "Unavailable"],
      ["Inference latency", isNum(s.last_latency_seconds) ? seconds(s.last_latency_seconds) : "Unavailable"],
      ["Inference rate", isNum(s.tokens_per_second) ? `${formatNum(s.tokens_per_second)} tokens/s` : "Unavailable"],
      [configSnapshot?.sable_bundle_id ? "Latest valid model choice" : "Latest accepted action",
        s.last_action?.display || s.last_action?.summary || "Unavailable"], ["Detailed backend error", s.error || "None recorded"]]) {
      table.append(node("dt", label), node("dd", value));
    }
    tech.append(table); panel.append(tech);
  }

  function metric(label, value, detail = "") {
    const box = node("article", undefined, "metric-card"); box.append(node("span", label), node("strong", value));
    if (detail) box.append(node("small", detail)); return box;
  }
  function makeComparison(arms) {
    const tableWrap = node("div", undefined, "comparison-table-wrap");
    const table = node("table", undefined, "comparison-table");
    const head = node("thead"), tr = node("tr"); tr.append(node("th", "Metric", "sticky-first"));
    for (const [index, arm] of arms.entries()) tr.append(node("th", `Arm ${arm.index ?? index + 1} · ${arm.arm || "Unnamed arm"}`));
    if (arms.length > 1) tr.append(node("th", "Difference · last vs first"));
    head.append(tr); table.append(head);
    const rows = [
      ["Accepted decisions", arm => isNum(arm.qualified) ? arm.qualified : null, "decisions"],
      ["Recorded actions", arm => isNum(arm.durable) ? arm.durable : null, "actions"],
      ["read_unread", arm => isNum(arm.actions?.categories?.read_unread) ? arm.actions.categories.read_unread : null, "choices"],
      ["next_page", arm => isNum(arm.actions?.categories?.next_page) ? arm.actions.categories.next_page : null, "choices"],
      ["Total reading", arm => isNum(arm.actions?.total_reading) ? arm.actions.total_reading : null, "choices"],
      ["Invalid responses", arm => isNum(arm.actions?.invalid) ? arm.actions.invalid : null, "responses"],
      ["Wall time", arm => isNum(arm.wall_seconds) ? arm.wall_seconds : null, "s"],
      ["Moves", arm => arm.measure?.kinds && isNum(arm.measure.kinds.move) ? arm.measure.kinds.move : null, "actions"],
      ["Distinct environmental interactions", arm => isNum(arm.measure?.unique_environment_interactions) ? arm.measure.unique_environment_interactions : null, "interactions"],
      ["Distinct local reading passages", arm => isNum(arm.measure?.distinct_local_passages) ? arm.measure.distinct_local_passages : null, "passages"],
      ["Near-duplicate journal entries", arm => isNum(arm.measure?.near_duplicate_journals) ? arm.measure.near_duplicate_journals : null, "entries"],
      ["Journal allowance", arm => arm.journal_policy?.limit ?? "Unlimited", "entries / world hour"],
      ["Correspondence", arm => arm.config?.correspondence ?? "home_terminal", "mode"],
      ["Correspondence available", arm => arm.correspondence?.available_decisions, "decisions"],
      ["Messages sent", arm => arm.correspondence?.messages_sent, "messages"],
      ["Replies read", arm => arm.correspondence?.replies_read, "replies"],
      ["Blocked journal opportunities", arm => arm.blocked_journal_opportunities?.length ?? 0, "decisions"],
      ["Completed linked intentions", arm => isNum(arm.measure?.linked_completed_intentions) ? arm.measure.linked_completed_intentions : null, "intentions"],
    ];
    const body = node("tbody");
    for (const [label, get, unit] of rows) {
      const row = node("tr"); row.append(node("th", label, "sticky-first"));
      const values = arms.map(get);
      for (const value of values) row.append(node("td", value === null ? "Unavailable" : `${isNum(value) ? formatNum(value) : value} ${unit}`));
      if (arms.length > 1) {
        const delta = values.every(isNum) ? values.at(-1) - values[0] : null;
        row.append(node("td", delta === null ? "Unavailable" : `${delta > 0 ? "+" : ""}${formatNum(delta)} ${unit}`));
      }
      body.append(row);
    }
    table.append(body); tableWrap.append(table); return tableWrap;
  }

  function renderConfigure(force = false) {
    const panel = viewNodes.configure; if (!panel) return;
    if (!force && panel.dataset.draftRevision === JSON.stringify(draft)) return;
    panel.replaceChildren(); panel.dataset.draftRevision = JSON.stringify(draft);
    const form = node("form", undefined, "configure-form"); draftForm = form;
    form.addEventListener("submit", event => event.preventDefault());
    form.append(node("div", draftId ? (changed() ? "Draft · unsaved" : "Editable configuration") : "New draft",
      "draft-label"));
    const experiment = node("section", undefined, "form-section"); experiment.append(node("h2", "Experiment"));
    const primaryFields = node("div", undefined, "field-grid");
    const modelChoices = [...new Set([draft.model, ...(caps?.models || []), ...(caps?.mock_available ? ["mock:fixture"] : [])])]
      .map(model => [model, model]);
    primaryFields.append(field("Experiment name", textInput("name", draft.name), "Up to 80 characters."),
      field("Model", selectInput("model", modelChoices, draft.model)),
      field("Execution mode", selectInput("device", [["cpu", "CPU"], ["gpu", caps?.can_start_gpu ? "GPU" : "GPU · local owner only"],
        ...(caps?.mock_available ? [["mock", "Mock fixture"]] : [])], draft.device),
        draft.device === "gpu" ? "Local Administrator Start creates and consumes one signed receipt for this exact run. No calendar or after-hours check is added. The existing private key must be present; a missing key blocks Start. GPU telemetry, model profile and the worker lease are checked at Start and during the run." : ""),
      field(draft.sable_bundle_id ? "Prepared requests per condition" : "Accepted decisions per arm",
        textInput("decisions", draft.decisions, "number"), draft.sable_bundle_id ?
          "48 sealed requests per condition; invalid model responses are counted separately." : "1–1,000 per arm."),
      field(draft.sable_bundle_id ? "Condition count" : "Arm count",
        selectInput("arm_count", [1, 2, 3, 4].map(n => [String(n), String(n)]), draft.arms.length)));
    experiment.append(primaryFields);
    const summary = node("p", undefined, "draft-total"); summary.dataset.role = "draft-total";
    experiment.append(summary);
    const presetRow = node("div", undefined, "actions-row");
    if (!draft.sable_bundle_id) presetRow.append(button("Preset · 2 × 1,000 memory OFF / ON", () => {
      readDraftForm(); draft.device = caps?.can_start_gpu ? "gpu" : "cpu"; draft.decisions = 1000;
      draft.speed = "fast"; draft.arms = [blankArm("Memory OFF"), blankArm("Memory ON", true)];
      renderConfigure(true); showTab("configure");
    }, "secondary"));
    const importFile = node("input"); importFile.type = "file"; importFile.accept = "application/json,.json";
    importFile.hidden = true;
    importFile.addEventListener("change", async () => {
      try {
        const file = importFile.files?.[0]; if (!file || file.size > 65536) throw new Error("Choose a Test Lab JSON configuration under 64 KiB.");
        const value = JSON.parse(await file.text());
        if (!value || typeof value !== "object" || !Array.isArray(value.arms) || !value.arms.length ||
            typeof value.model !== "string" || typeof value.name !== "string") {
          throw new Error("This file is not a Test Lab configuration.");
        }
        if (!confirmDiscard()) return;
        draftId = undefined; draft = value; savedDraft = ""; readiness = undefined;
        renderConfigure(true); showTab("configure");
        setMessage("Imported an editable draft. Save validates every setting before any experiment can start.", "success");
      } catch (error) { setMessage(error.message || String(error), "error"); }
    });
    if (!draft.sable_bundle_id) presetRow.append(button("Import configuration JSON", () => importFile.click(), "secondary"), importFile);
    const sableFile = node("input"); sableFile.type = "file"; sableFile.multiple = true;
    sableFile.accept = "application/json,.json,application/x-ndjson,.jsonl"; sableFile.hidden = true;
    sableFile.addEventListener("change", async () => {
      try {
        const files = [...(sableFile.files || [])];
        if (!files.length || files.length !== 2 || files.some(file => file.size > 2 * 1024 * 1024))
          throw new Error("Select exactly public-summary.json and private-matched-requests.jsonl; each must be under 2 MiB.");
        const summaryFile = files.find(file => file.name === "public-summary.json");
        const requestFile = files.find(file => file.name === "private-matched-requests.jsonl");
        if (!summaryFile || !requestFile) throw new Error("The selected folder must contain the exact two sealed Sable bundle files.");
        const [summaryBuffer, requestBuffer] = await Promise.all([summaryFile.arrayBuffer(), requestFile.arrayBuffer()]);
        const verified = await api("test-lab/sable-bundle/import", {
          public_summary_b64: encodeBase64(summaryBuffer),
          private_requests_b64: encodeBase64(requestBuffer)});
        if (!verified.verified || verified.requests !== 96 || verified.pairs !== 48)
          throw new Error("The backend did not verify the complete 96-request bundle.");
        if (!confirmDiscard()) return;
        draftId = undefined; draft = {...initial(), name: "Sable neutral action order · 96 requests",
          model: "qwen3.8:27b", device: "gpu", decisions: 48, context: 4096, tokens: 640,
          temperature: .65, thinking: false, fixture: "fresh", speed: "fast",
          arms: [blankArm("Existing order"), blankArm("Neutral order")],
          sable_bundle_id: verified.bundle_id, sable_window_end_utc: ""};
        savedDraft = ""; readiness = undefined; renderConfigure(true); showTab("configure");
        setMessage(`Verified and imported 48 matched pairs across ${verified.scenarios.length} disposable states. No inference was run.`, "success");
      } catch (error) { setMessage(error.message || String(error), "error"); }
      finally { sableFile.value = ""; }
    });
    if (!draft.sable_bundle_id) presetRow.append(button("Import sealed Sable bundle", () => {
      if (!caps?.can_start_gpu) throw new Error("Sealed Sable bundles can be imported from the local Windows Administrator session.");
      sableFile.click();
    }, "secondary"), sableFile);
    if (draft.sable_bundle_id) {
      experiment.append(node("p", `Sealed request bundle · ${draft.sable_bundle_id} · 96 model choices · GPU only`, "muted"));
      experiment.append(button("Clear sealed bundle", () => {
        readDraftForm(); delete draft.sable_bundle_id; delete draft.sable_window_end_utc;
        savedDraft = ""; readiness = undefined; renderConfigure(true);
      }, "secondary"));
    }
    experiment.append(presetRow); form.append(experiment);

    const advanced = node("details", undefined, "form-section advanced-settings");
    advanced.open = advancedOpen;
    advanced.addEventListener("toggle", () => { advancedOpen = advanced.open; });
    const advancedSummary = node("summary", undefined, "advanced-summary");
    advancedSummary.append(node("strong", "Advanced"), node("span", undefined, "advanced-summary-values"));
    advanced.append(advancedSummary);
    const features = node("section", undefined, "form-section feature-section");
    features.append(node("h2", "Arm features"), node("p", draft.sable_bundle_id ?
      "The sealed requests already contain the captured prompt and observation. World feature switches do not run in this comparison." :
      "Select each capability independently for each arm.", "muted"));
    const featureNote = node("p", "Habituation is unavailable in this candidate.", "feature-unavailable"); features.append(featureNote);
    const tableWrap = node("div", undefined, "feature-matrix-wrap");
    const matrix = node("table", undefined, "feature-matrix");
    const head = node("thead"), header = node("tr"); header.append(node("th", "Feature"));
    draft.arms.forEach((arm, index) => {
      const th = node("th", undefined, "arm-column");
      th.append(field(`Arm ${index + 1} name`, textInput(`arm_${index}_name`, arm.name), "Distinct name, up to 32 characters."));
      const allCognition = button("All cognition features: " + (SWITCHES.every(key => arm.cognitive[key]) ? "On" : "Off"),
        () => {
          readDraftForm();
          const allOn = !SWITCHES.every(key => draft.arms[index].cognitive[key]);
          draft.arms[index].cognitive = Object.fromEntries(SWITCHES.map(key => [key, allOn]));
          renderConfigure(true);
        }, "compact-toggle");
      allCognition.setAttribute("aria-label", `Toggle all cognitive workspace features for arm ${index + 1}; does not change opportunity projection`);
      th.append(allCognition); header.append(th);
    });
    head.append(header); matrix.append(head);
    const rows = [["opportunities", "Opportunity projection"], ...SWITCHES.map(key => [key,
      key.replaceAll("_", " ").replace(/\b\w/g, char => char.toUpperCase())])];
    const body = node("tbody");
    for (const [feature, label] of rows) {
      const tr = node("tr"); tr.dataset.feature = feature;
      const featureCell = node("th", label); tr.append(featureCell);
      draft.arms.forEach((arm, index) => {
        const td = node("td"); const cb = node("input"); cb.type = "checkbox";
        cb.checked = feature === "opportunities" ? Boolean(arm.opportunities) : Boolean(arm.cognitive[feature]);
        const accessible = `${label}, ${arm.name || `Arm ${index + 1}`}`; cb.setAttribute("aria-label", accessible);
        cb.name = `arm_${index}_${feature}`;
        const labelRow = node("label", undefined, "matrix-check"); labelRow.append(cb, node("span", accessible)); td.append(labelRow); tr.append(td);
      });
      if (draft.arms.length > 1 && draft.arms.some(arm => (feature === "opportunities" ? arm.opportunities : arm.cognitive[feature]) !==
          (feature === "opportunities" ? draft.arms[0].opportunities : draft.arms[0].cognitive[feature]))) tr.classList.add("different");
      body.append(tr);
    }
    matrix.append(body); tableWrap.append(matrix); features.append(tableWrap); advanced.append(features);
    const journalSection = node("section", undefined, "form-section");
    journalSection.append(node("h2", "Journal allowance"),
      node("p", "Completed entries per rolling 60 world minutes. Each arm has its own policy.", "muted"));
    const journalFields = node("div", undefined, "field-grid advanced-grid");
    draft.arms.forEach((arm, index) => {
      const mode = selectInput(`arm_${index}_journal_mode`, [["unlimited", "Unlimited"], ["limited", "Limited"]],
        arm.journal_limit == null ? "unlimited" : "limited");
      const count = textInput(`arm_${index}_journal_limit`, arm.journal_limit ?? 10, "number");
      count.min = "0"; count.max = "1000"; count.disabled = arm.journal_limit == null;
      const countField = field(`${arm.name} completed entries`, count, "0–1,000 per world hour.");
      countField.hidden = arm.journal_limit == null;
      mode.addEventListener("change", () => { count.disabled = mode.value === "unlimited"; countField.hidden = count.disabled; });
      journalFields.append(field(`${arm.name} journal policy`, mode), countField);
    });
    journalSection.append(journalFields); advanced.append(journalSection);
    const correspondenceSection = node("section", undefined, "form-section");
    correspondenceSection.append(node("h2", "Correspondence availability"),
      node("p", "Each arm uses its own isolated mailbox. Availability does not imply an interest in writing.", "muted"));
    const correspondenceFields = node("div", undefined, "field-grid advanced-grid");
    draft.arms.forEach((arm, index) => correspondenceFields.append(field(`${arm.name} correspondence`,
      selectInput(`arm_${index}_correspondence`, [["disabled", "Disabled"], ["home_terminal", "Home terminal"],
        ["portable", "Portable"]], arm.correspondence || "home_terminal"))));
    correspondenceSection.append(correspondenceFields); advanced.append(correspondenceSection);
    const settingsSection = node("section", undefined, "form-section advanced-model-settings");
    settingsSection.append(node("h2", draft.sable_bundle_id ? "Captured model profile and stop cutoff" : "Model and execution settings"));
    const settings = node("div", undefined, "field-grid advanced-grid");
    if (draft.sable_bundle_id) {
      settings.append(field("Context window", textInput("context", draft.context, "number"), "Captured request value · 4,096."),
        field("Maximum output", textInput("tokens", draft.tokens, "number"), "Captured request value · 640."),
        field("Temperature", textInput("temperature", draft.temperature, "number"), "Captured request value · 0.65."),
        field("Thinking mode", selectInput("thinking", [["false", "Off"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]], draft.thinking)));
    } else {
      settings.append(field("CPU threads", textInput("cpu_threads", draft.cpu_threads, "number"), "1–32."),
        field("Context window", textInput("context", draft.context, "number"), "1,024–32,768 tokens."),
        field("Maximum output", textInput("tokens", draft.tokens, "number"), "64–4,096 tokens."),
        field("Temperature", textInput("temperature", draft.temperature, "number"), "0–2."),
        field("Thinking mode", selectInput("thinking", [["false", "Off"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]], draft.thinking)),
        field("Disposable fixture", selectInput("fixture", (caps?.fixtures || ["fresh"]).map(f => [f,
          f.startsWith("saved:") ? `Saved fixture · ${f.slice(6, 14)}` : f.replaceAll("_", " ")]), draft.fixture)),
        field("Simulation pace", selectInput("speed", [["fast", "Fastest valid"], ["normal", "Normal activity pace"]], draft.speed)));
    }
    if (draft.sable_bundle_id) {
      const end = textInput("sable_window_end", localInputValue(draft.sable_window_end_utc), "datetime-local");
      settings.append(field("Planned latest stop time (local time)", end,
        "This cutoff is not a GPU reservation or owner authorization. The worker stops before the 120-second restoration margin; Start still requires the existing owner receipt and GPU checks."));
    }
    settingsSection.append(settings); advanced.append(settingsSection);
    if (draft.sable_bundle_id) {
      features.replaceChildren(node("h2", "Captured request conditions"),
        node("p", "The sealed system prompt, observation, schema, model profile, and legal-action set are the inference inputs. This comparison does not instantiate a world, apply cognition switches, execute actions, or advance simulated time.", "muted"),
        node("p", "Existing order · Neutral order", "muted"));
      journalSection.remove();
      correspondenceSection.remove();
    }
    form.append(advanced);
    const validation = node("div", undefined, "draft-validation"); validation.setAttribute("aria-live", "polite");
    form.append(validation);
    const readinessBox = node("section", undefined, "config-readiness"); readinessBox.dataset.role = "readiness";
    readinessBox.hidden = !readiness;
    if (readiness) renderReadiness(readinessBox);
    form.append(readinessBox);
    const footer = node("div", undefined, "configure-footer");
    const hint = node("p", draft.sable_bundle_id ?
      "Start rechecks the sealed bundle and existing local-owner receipt, model, and GPU controls; it does not start a world." :
      "Start validates the selected local model, fixture, and active resource conditions.", "muted"); hint.dataset.role = "start-hint";
    const actions = node("div", undefined, "configure-actions");
    actions.append(button("Check readiness", () => checkReadiness(), "secondary"),
      button("Duplicate", () => duplicateConfig(), "secondary"),
      button("Save configuration", () => saveConfig(), "secondary"),
      button("Start experiment", () => startRun(), "primary"));
    footer.append(hint, actions); form.append(footer);
    panel.append(form);
    form.addEventListener("input", () => { readDraftForm(); updateDraftPresentation(); });
    form.addEventListener("change", event => {
      if (event.target?.name === "arm_count") {
        readDraftForm();
        const count = Number(event.target.value);
        while (draft.arms.length < count) draft.arms.push(blankArm(`Arm ${draft.arms.length + 1}`));
        draft.arms.length = count; readiness = undefined; renderConfigure(true); return;
      }
      readDraftForm(); readiness = undefined; updateDraftPresentation();
      if (event.target?.name?.startsWith("arm_") && event.target.type === "checkbox") {
        const name = event.target.name; renderConfigure(true);
        draftForm?.querySelector(`[name="${CSS.escape(name)}"]`)?.focus({preventScroll: true});
      }
    });
    if (draft.sable_bundle_id) {
      for (const control of form.querySelectorAll("input, select"))
        if (!["name", "sable_window_end"].includes(control.name)) control.disabled = true;
      for (const control of features.querySelectorAll("button")) control.disabled = true;
    }
    updateDraftPresentation();
  }

  function readDraftForm() {
    if (!draftForm) return draft;
    const data = new FormData(draftForm);
    const arms = draft.sable_bundle_id ? draft.arms.map(arm => ({...arm, cognitive: {...arm.cognitive}})) : draft.arms.map((arm, index) => ({
      name: String(data.get(`arm_${index}_name`) ?? arm.name).trim(),
      opportunities: data.has(`arm_${index}_opportunities`), habituation: false,
      journal_limit: data.get(`arm_${index}_journal_mode`) === "unlimited" ? null : Number(data.get(`arm_${index}_journal_limit`)),
      correspondence: String(data.get(`arm_${index}_correspondence`) ?? arm.correspondence ?? "home_terminal"),
      cognitive: Object.fromEntries(SWITCHES.map(key => [key, data.has(`arm_${index}_${key}`)])),
    }));
    draft = {name: String(data.get("name") ?? draft.name).trim(), model: String(data.get("model") ?? draft.model),
      device: String(data.get("device") ?? draft.device), cpu_threads: Number(data.get("cpu_threads") ?? draft.cpu_threads),
      context: Number(data.get("context") ?? draft.context), tokens: Number(data.get("tokens") ?? draft.tokens),
      temperature: Number(data.get("temperature") ?? draft.temperature),
      thinking: data.has("thinking") ? (data.get("thinking") === "false" ? false : String(data.get("thinking"))) : draft.thinking,
      decisions: Number(data.get("decisions") ?? draft.decisions), fixture: String(data.get("fixture") ?? draft.fixture),
      speed: String(data.get("speed") ?? draft.speed), arms,
      ...(draft.sable_bundle_id ? {sable_bundle_id: draft.sable_bundle_id,
        sable_window_end_utc: data.get("sable_window_end") ?
          new Date(data.get("sable_window_end")).toISOString() : draft.sable_window_end_utc} : {})};
    return draft;
  }
  function updateDraftPresentation() {
    const total = root.querySelector('[data-role="draft-total"]');
    if (total) total.textContent = draft.sable_bundle_id ?
      `${draft.arms.length} conditions × ${formatNum(draft.decisions)} = ${formatNum(draft.arms.length * draft.decisions)} prepared requests · invalid responses counted separately` :
      `${draft.arms.length} arms × ${formatNum(draft.decisions)} = ${formatNum(draft.arms.length * draft.decisions)} accepted decisions`;
    const advanced = root.querySelector(".advanced-summary-values");
    if (advanced) advanced.textContent = draft.sable_bundle_id ?
      `Sealed request inputs · context ${formatNum(draft.context)} · output ${formatNum(draft.tokens)} · thinking off` :
      `Arm features · context ${formatNum(draft.context)} · output ${formatNum(draft.tokens)} · ${draft.fixture}`;
    renderHeading();
    if (draftForm) {
      const errors = validateDraft(draft);
      const box = draftForm.querySelector(".draft-validation"); box.replaceChildren();
      for (const error of errors) box.append(node("p", error, "inline-error"));
      const start = [...draftForm.querySelectorAll("button")].find(b => b.textContent === "Start experiment");
      const restricted = draft.device === "gpu" && !caps?.can_start_gpu;
      start.disabled = errors.length > 0 || restricted;
      draftForm.querySelector('[data-role="start-hint"]').textContent = restricted ?
        "GPU runs can be started from the local owner session." : errors[0] ||
        (draft.sable_bundle_id ?
          "Start rechecks the sealed bundle and existing local-owner receipt, model, and GPU controls; it does not start a world." :
          "Start validates the selected local model, fixture, and active resource conditions.");
    }
    readiness = undefined;
    renderRail();
  }
  function validateDraft(value) {
    const errors = [];
    if (!value.name || value.name.length > 80) errors.push("Name the experiment in 80 characters or fewer.");
    if (!Number.isInteger(value.decisions) || value.decisions < 1 || value.decisions > 1000) errors.push("Decisions per arm must be 1–1,000.");
    if (value.arms.length < 1 || value.arms.length > 4 || value.arms.length * value.decisions > 2000) errors.push("The experiment may use 1–4 arms and at most 2,000 total decisions.");
    if (new Set(value.arms.map(arm => arm.name)).size !== value.arms.length || value.arms.some(arm => !arm.name || arm.name.length > 32)) errors.push("Arm names must be distinct and at most 32 characters.");
    if (value.arms.some(arm => arm.journal_limit !== null && (!Number.isInteger(arm.journal_limit) || arm.journal_limit < 0 || arm.journal_limit > 1000))) errors.push("Journal allowance must be Unlimited or 0–1,000 per world hour.");
    if (value.arms.some(arm => !["disabled", "home_terminal", "portable"].includes(arm.correspondence || "home_terminal"))) errors.push("Choose a correspondence mode for each arm.");
    if (value.device === "gpu" && !caps?.can_start_gpu) errors.push("GPU starts are restricted to the local owner session.");
    if (value.sable_bundle_id) {
      if (value.device !== "gpu" || value.model !== "qwen3.8:27b" || value.decisions !== 48 ||
          value.arms.length !== 2 || value.arms[0].name !== "Existing order" || value.arms[1].name !== "Neutral order" ||
          value.context !== 4096 || value.tokens !== 640 || value.temperature !== .65 || value.thinking !== false || value.speed !== "fast")
        errors.push("The sealed Sable profile is fixed to 2 × 48 Qwen 27B GPU requests, 4096 context, 640 output, temperature 0.65, thinking off, and fastest pace.");
      const end = Date.parse(value.sable_window_end_utc || "");
      if (!Number.isFinite(end) || end - Date.now() < 120000 || end - Date.now() > 3600000)
        errors.push("Set a planned stop cutoff between two minutes and one hour from now; this does not authorize or reserve GPU time.");
    }
    return errors;
  }
  function renderReadiness(target) {
    target.replaceChildren();
    if (!readiness) { target.hidden = true; return; }
    target.hidden = false;
    target.append(node("h3", `Readiness preview · ${readiness.state}`, `readiness-${readiness.state.toLowerCase()}`),
      node("p", readiness.summary), node("small", `Checked ${new Date(readiness.observed_utc).toLocaleTimeString()} · expires ${new Date(readiness.expires_utc).toLocaleTimeString()}`));
    const list = node("ul", undefined, "readiness-list");
    for (const check of readiness.checks || []) list.append(node("li", `${check.state} · ${check.name}: ${check.summary}`));
    target.append(list);
  }
  async function checkReadiness() {
    readDraftForm();
    readiness = await api("test-lab/readiness", {config: draft});
    renderReadiness(draftForm.querySelector('[data-role="readiness"]'));
    setMessage(`Readiness checked: ${readiness.state}. Start repeats required checks.`, readiness.state.toLowerCase());
  }
  async function saveConfig() {
    readDraftForm();
    const result = await api("test-lab/config/save", {id: draftId, config: draft});
    draftId = result.id; draft = result.config; savedDraft = JSON.stringify(draft); readiness = undefined;
    await loadData(); renderConfigure(true); setMessage("Configuration saved.", "success");
  }
  async function duplicateConfig() {
    readDraftForm();
    if (!draftId) { setMessage("Save this configuration before duplicating it.", "warning"); return; }
    const result = await api("test-lab/config/duplicate", {id: draftId});
    draftId = result.id; draft = result.config; savedDraft = JSON.stringify(draft); readiness = undefined;
    await loadData(); renderConfigure(true); setMessage("Configuration duplicated.", "success");
  }
  async function deleteConfig(id) {
    const cfg = configs.find(item => item.id === id); if (!cfg) return;
    const editing = draftId === id;
    const unsaved = editing && changed() ? " Unsaved edits to this draft will also be discarded." : "";
    if (!confirm(`Permanently delete saved configuration “${cfg.name}” (${id.slice(0, 8)})? Recorded runs and their files will remain.${unsaved}`)) return;
    const result = await api(`test-lab/config/${id}/delete`, {});
    if (editing) { draftId = undefined; draft = initial(); savedDraft = JSON.stringify(draft); readiness = undefined; }
    await loadData(); renderRail(); renderConfigure(true);
    setMessage(`Deleted saved configuration. ${result.runs_retained} recorded run${result.runs_retained === 1 ? "" : "s"} retained.`, "success");
  }
  function confirmDiscard() { return !changed() || confirm("Discard the unsaved configuration changes?"); }
  function loadConfig(id) {
    if (!confirmDiscard()) return;
    const found = configs.find(cfg => cfg.id === id); if (!found) return;
    draftId = id; draft = structuredClone(found); savedDraft = JSON.stringify(draft); readiness = undefined;
    showTab("configure"); renderConfigure(true); setMessage("Loaded editable configuration. Recorded runs remain unchanged.");
  }
  function newDraft() {
    if (!confirmDiscard()) return;
    draftId = undefined; draft = initial(); savedDraft = JSON.stringify(draft); readiness = undefined;
    showTab("configure"); renderConfigure(true);
  }
  function openConfigure() { showTab("configure"); }
  async function startRun() {
    readDraftForm();
    const errors = validateDraft(draft); if (errors.length) { setMessage(errors[0], "warning"); return; }
    const saved = await api("test-lab/config/save", {id: draftId, config: draft});
    draftId = saved.id; draft = saved.config; savedDraft = JSON.stringify(draft);
    const requestId = startRun.pending ?? (startRun.pending = crypto.randomUUID().replaceAll("-", ""));
    const result = await api("test-lab/run/start", {config_id: draftId, request_id: requestId});
    startRun.pending = undefined; runId = result.id; statusData = undefined; afterEvent = 0; activityRows = [];
    await loadData(); showTab("overview"); await pollRun(); setMessage("Experiment started.", "success");
  }

  async function selectRun(id) {
    runId = id; statusData = undefined; afterEvent = 0; activityRows = [];
    currentTab = "overview"; syncTabs();
    await pollRun();
  }
  async function deleteRun(id) {
    const row = runs.find(item => item.id === id); if (!row || ACTIVE.has(row.status?.state)) return;
    if (!confirm(`Permanently delete run ${id} and its disposable evidence? This cannot be undone.`)) return;
    await api(`test-lab/run/${id}/delete`, {});
    if (runId === id) { runId = undefined; statusData = undefined; activityRows = []; }
    await loadData(); setMessage(`Deleted run ${id.slice(0, 8)} and its disposable evidence.`, "success");
    renderOverview(true); renderEvidence(true); renderActivity(true); renderActiveBar();
  }
  async function command(action) {
    if (!runId) return;
    if (action === "cancel" && !confirm(`Stop run ${runId.slice(0, 8)}? Partial evidence will be retained.`)) return;
    if (action === "emergency-stop" && !confirm("Emergency stop only this Test Lab worker now? Partial evidence will be retained.")) return;
    await api(`test-lab/run/${runId}/${action}`, {}); await pollRun();
    if (viewNodes.overview.contains(document.activeElement)) renderOverview(true);
    renderActiveBar();
  }

  async function pollRun() {
    if (!runId || polling) return;
    polling = true;
    try {
      const next = await api(`test-lab/status/${runId}`);
      statusData = next;
      const historyRun = runs.find(item => item.id === runId);
      if (historyRun) historyRun.status = next;
      updateRailRun(historyRun || {id: runId, status: next});
      if (!root.querySelector('[data-role="active-run-bar"]')?.contains(document.activeElement)) renderActiveBar();
      if (currentTab === "overview" && !viewNodes.overview.contains(document.activeElement)) renderOverview(true);
      if (currentTab === "activity") await updateActivity(false);
      if (currentTab === "evidence" && !viewNodes.evidence.contains(document.activeElement)) renderEvidence(true);
    } catch (error) {
      refreshError = error.message || "Connection unavailable";
      if (currentTab === "overview") {
        const info = node("p", `Status refresh unavailable: ${refreshError}. Last recorded state remains shown.`, "inline-error");
        const panel = viewNodes.overview; if (!panel.querySelector(".refresh-error")) { info.classList.add("refresh-error"); panel.prepend(info); }
      }
    } finally { polling = false; }
  }

  function renderActivity(force = false) {
    const panel = viewNodes.activity; if (!panel) return;
    if (!force) return;
    panel.replaceChildren();
    if (!runId) { panel.append(node("p", "Select a recorded run to inspect its actions.", "empty-note")); return; }
    const toolbar = node("div", undefined, "activity-toolbar");
    const cfg = runConfig(); const count = Math.max(1, cfg?.arms?.length || statusData?.current_arm || 1);
    const armChoices = Array.from({length: count}, (_, i) => [String(i + 1), `Arm ${i + 1}${cfg?.arms?.[i]?.name ? ` · ${cfg.arms[i].name}` : ""}`]);
    const armSelect = selectInput("activity-arm", armChoices, armForActivity); armSelect.setAttribute("aria-label", "Activity arm");
    armSelect.addEventListener("change", () => { armForActivity = Number(armSelect.value); afterEvent = 0; activityRows = []; updateActivity(true); });
    const follow = node("input"); follow.type = "checkbox"; follow.checked = followLatest; follow.id = "follow-latest";
    follow.addEventListener("change", () => { followLatest = follow.checked; });
    const followLabel = node("label", undefined, "follow-label"); followLabel.append(follow, node("span", "Follow latest events"));
    const resume = button("Resume following", () => { followLatest = true; follow.checked = true;
      const list = panel.querySelector(".activity-list"); if (list) list.scrollTop = list.scrollHeight; }, "secondary");
    resume.hidden = followLatest;
    toolbar.append(field("Arm", armSelect), followLabel, resume); panel.append(toolbar);
    const sealed = Boolean(cfg?.sable_bundle_id);
    const summary = node("p", sealed ?
      "Each row is one model response to a prepared observation; choices were not executed as world actions." :
      "Event IDs identify world records; event count is not the accepted-decision count.", "muted"); panel.append(summary);
    const listWrap = node("div", undefined, "activity-table-wrap"); const table = node("table", undefined, "activity-table");
    const head = node("thead"), tr = node("tr"); for (const label of [sealed ? "Request time" : "Simulated time", "Arm",
      sealed ? "Model choice" : "Action", "Description", "Event ID"]) tr.append(node("th", label));
    head.append(tr); table.append(head); const body = node("tbody"); body.className = "activity-list"; table.append(body); listWrap.append(table); panel.append(listWrap);
    listWrap.addEventListener("scroll", () => {
      if (listWrap.scrollHeight - listWrap.scrollTop - listWrap.clientHeight > 24 && followLatest) {
        followLatest = false; follow.checked = false; resume.hidden = false;
      }
    });
    updateActivity(true);
  }
  async function updateActivity(reset) {
    if (!runId || !viewNodes.activity) return;
    const body = viewNodes.activity.querySelector(".activity-list"); if (!body) { renderActivity(true); return; }
    if (reset) { afterEvent = 0; activityRows = []; body.replaceChildren(); }
    const result = await api(`test-lab/actions/${runId}/${armForActivity}?after=${afterEvent}`);
    for (const row of result.actions || []) {
      activityRows.push(row); afterEvent = Math.max(afterEvent, row.event_id);
      const tr = node("tr");
      const tick = cfg?.sable_bundle_id ? "Not simulated" :
        isNum(row.tick) ? `T+${formatNum(row.tick)} s` : "Unavailable";
      tr.append(node("td", row.utc ? new Date(row.utc).toLocaleString() + ` · ${tick}` : tick),
        node("td", `Arm ${armForActivity}`), node("td", row.kind || "Unavailable"),
        node("td", row.display || row.summary || "Unavailable"), node("td", `#${row.event_id}`)); body.append(tr);
    }
    if (!activityRows.length) body.replaceChildren();
    const wrap = viewNodes.activity.querySelector(".activity-table-wrap");
    if (followLatest && wrap) wrap.scrollTop = wrap.scrollHeight;
    const resume = viewNodes.activity.querySelector(".follow-label")?.parentElement?.querySelector("button");
    if (resume) resume.hidden = followLatest;
  }

  function renderEvidence(force = false) {
    const panel = viewNodes.evidence; if (!panel) return;
    panel.replaceChildren();
    if (!runId || !statusData) { panel.append(node("p", "Select a run to inspect its evidence.", "empty-note")); return; }
    panel.append(node("p", `Evidence for ${statusData.config?.name || "recorded run"} · full run ID ${runId}`, "evidence-intro"));
    const location = node("div", undefined, "evidence-location");
    location.append(node("strong", "Where the files go"),
      node("p", "Use Download below to save a copy to your browser's Downloads folder. Original run files stay on the Windows host."));
    if (caps?.run_root) {
      const path = `${caps.run_root}\\${runId}`;
      location.append(node("code", path));
      location.append(button("Copy folder path", async () => {
        await navigator.clipboard.writeText(path); setMessage("Run folder path copied.", "success");
      }, "secondary"));
    }
    panel.append(location);
    const available = new Set(statusData.exports_available || []);
    const groups = [
      ["Results", [["results.json", "JSON results"], ["report.md", "Comparison report"], ["status.json", "Recorded status"]]],
      ["Provenance", [["config.json", "Recorded configuration"], ["sha256.json", "Evidence hashes"],
        ["source_receipt.json", "Source receipt"], ["profile.json", "Model profile"]]],
      ["GPU and diagnostics", [["clearance_receipt.json", "Legacy owner-clearance record"], ["forecast.json", "Measured forecast"],
        ["gpu_baseline.json", "GPU desktop baseline"], ["resources.jsonl", "Resource trace"],
        ["model-load.json", "Local model load"], ["residency.jsonl", "GPU model residency"],
        ["release.json", "GPU release receipt"], ["preflight-inference.jsonl", "Preflight inference trace"]]],
    ];
    if (statusData.config?.sable_bundle_id) groups.push(["Sealed Sable comparison", [
      ["sable-evidence/public-summary.json", "Paired results and effect estimates"],
      ["sable-inference.jsonl", "Instrumented Ollama wire trace"],
      ["sable-evidence/private-execution.jsonl", "Full sealed requests and responses · local owner only"]]]);
    for (const [title, entries] of groups) {
      const section = node("section", undefined, "evidence-group"); section.append(node("h2", title));
      for (const [path, label] of entries) section.append(evidenceRow(path, label, available.has(path)));
      panel.append(section);
    }
    const arms = Array.isArray(statusData.arms) ? statusData.arms : [];
    for (const arm of arms) {
      const section = node("section", undefined, "evidence-group"); section.append(node("h2", `Arm ${arm.index} · ${arm.arm || "Unnamed arm"}`));
      for (const [name, label] of [["actions.csv", "Action CSV"], ["actions.jsonl", "Action trace"],
        ["inference.jsonl", "Inference trace"], ["result.json", "Arm results"]])
        section.append(evidenceRow(`arm-${arm.index}/${name}`, label, available.has(`arm-${arm.index}/${name}`)));
      panel.append(section);
    }
    if (!arms.length) panel.append(node("p", ACTIVE.has(statusData.state) ? "Arm evidence becomes available as each arm is sealed." :
      "No completed arm evidence is available for this run.", "empty-note"));
  }
  function evidenceRow(path, label, available) {
    const row = node("div", undefined, "evidence-row");
    row.append(node("span", label, "evidence-name"), node("span", available ? "Available" : "Not recorded", available ? "evidence-available" : "evidence-missing"));
    const action = button(available ? "Download" : "Unavailable", () => downloadEvidence(path), "secondary");
    action.disabled = !available; action.dataset.artifact = path; row.append(action); return row;
  }
  async function downloadEvidence(path) {
    const blob = await api(`test-lab/export/${runId}/${path}`, undefined, true, true);
    const url = URL.createObjectURL(blob); const link = node("a"); link.href = url;
    link.download = path.split("/").at(-1); link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function loadData(render = true) {
    const [nextCaps, conf, runData] = await Promise.all([api("test-lab/capabilities"), api("test-lab/configs"), api("test-lab/runs")]);
    caps = nextCaps; configs = conf.configs || []; runs = runData.runs || [];
    if (!draftId && configs.length && JSON.stringify(draft) === savedDraft) {
      // Keep the new draft as a draft; never auto-load a saved record over it.
    }
    if (!runId && runs.length) { runId = runs[0].id; statusData = runs[0].status; currentTab = "overview"; }
    if (runId) statusData = runs.find(run => run.id === runId)?.status ?? statusData;
    if (render) renderRail();
    else for (const run of runs) updateRailRun(run);
    renderHeading();
    if (render || !root.querySelector('[data-role="active-run-bar"]')?.contains(document.activeElement)) renderActiveBar();
    return {configs, runs};
  }
  async function renew() {
    await loadData();
    renderOverview(true); renderEvidence(true); renderActivity(true); renderConfigure(true);
    syncTabs();
  }
  setInterval(() => {
    if (!root.isConnected || !runId) return;
    pollRun().catch(error => console.error(error));
  }, 2000);
  frame();
  const interval = setInterval(() => {
    if (!root.isConnected) { clearInterval(interval); return; }
    // Refresh rail data without changing the selected run or draft.
    loadData(!root.querySelector(".run-rail")?.contains(document.activeElement)).then(() => { if (currentTab === "configure") updateDraftPresentation(); })
      .catch(error => console.error(error));
  }, 10000);
  return {root, renew, report: setMessage};
}
