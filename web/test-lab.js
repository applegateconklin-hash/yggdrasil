// An authenticated WATCHTOWER view of the host's disposable Test Lab.
const SWITCHES = ["memory", "working", "procedural", "curiosity", "interests", "intentions", "learning"];
const blankArm = (name, memory = false) => ({name, opportunities: true, habituation: false,
  cognitive: Object.fromEntries(SWITCHES.map(key => [key, key === "memory" && memory]))});
const initial = () => ({name: "Memory comparison", model: "qwen3.8:27b", device: "cpu", cpu_threads: 8,
  context: 4096, tokens: 640, temperature: .65, thinking: false, decisions: 50,
  fixture: "journals", speed: "fast", arms: [blankArm("Memory off"), blankArm("Memory on", true)]});

export function createTestLab({api, report}) {
  const root = document.createElement("section"); root.className = "test-lab";
  let capabilities, configs = [], runs = [], selected, config = initial(), runId, lastAction = 0;
  let form, status, history, log, downloads, comparison, readinessPanel, readinessSnapshot, readinessTimer;
  const localDateTime = date => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  const el = (tag, text, className) => {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    if (className) item.className = className;
    return item;
  };
  const act = (label, fn, className = "") => {
    const item = el("button", label, className); item.type = "button";
    item.addEventListener("click", async () => {
      item.disabled = true;
      try { await fn(); } catch (error) { report(error.message); }
      finally { item.disabled = false; }
    });
    return item;
  };
  const field = (label, input) => {
    const item = el("label", label); item.append(input); return item;
  };
  const input = (type, value, name, min, max, step) => {
    const item = el("input"); item.type = type; item.name = name;
    if (type === "checkbox") item.checked = Boolean(value);
    else item.value = value;
    if (min !== undefined) item.min = min;
    if (max !== undefined) item.max = max;
    if (step !== undefined) item.step = step;
    return item;
  };
  const select = (name, values, value) => {
    const item = el("select"); item.name = name;
    for (const [key, label] of values) {
      const option = el("option", label); option.value = key; item.append(option);
    }
    item.value = String(value);
    return item;
  };

  function readForm() {
    if (!form) return config;
    const data = new FormData(form);
    const count = form.querySelectorAll(".lab-arm").length;
    config = {
      name: String(data.get("name")).trim(), model: String(data.get("model")), device: String(data.get("device")),
      cpu_threads: Number(data.get("cpu_threads")), context: Number(data.get("context")),
      tokens: Number(data.get("tokens")), temperature: Number(data.get("temperature")),
      thinking: data.get("thinking") === "false" ? false : String(data.get("thinking")),
      decisions: Number(data.get("decisions")), fixture: String(data.get("fixture")),
      speed: String(data.get("speed")),
      arms: Array.from({length: count}, (_, index) => ({
        name: String(data.get(`arm_${index}_name`)).trim(),
        opportunities: data.has(`arm_${index}_opportunities`), habituation: false,
        cognitive: Object.fromEntries(SWITCHES.map(key =>
          [key, data.has(`arm_${index}_${key}`)])),
      })),
    };
    return config;
  }

  function drawForm() {
    const prior = form;
    if (readinessPanel?.isConnected) readinessPanel.remove();
    form = el("form", undefined, "fields lab-form");
    const grid = el("div", undefined, "grid-fields");
    const modelOptions = [...new Set([config.model, ...(capabilities?.models ?? []),
      ...(capabilities?.mock_available ? ["mock:fixture"] : [])])].map(name => [name, name]);
    grid.append(field("Experiment name", input("text", config.name, "name", undefined, undefined)),
      field("Model", select("model", modelOptions, config.model)),
      field("Execution", select("device", [["cpu", "CPU"], ["gpu", "GPU"],
        ...(capabilities?.mock_available ? [["mock", "Mock fixture"]] : [])], config.device)),
      field("CPU threads", input("number", config.cpu_threads, "cpu_threads", 1, 32, 1)),
      field("Context tokens", input("number", config.context, "context", 1024, 32768, 1)),
      field("Output tokens", input("number", config.tokens, "tokens", 64, 4096, 1)),
      field("Temperature", input("number", config.temperature, "temperature", 0, 2, .01)),
      field("Thinking", select("thinking", [["false", "Off"], ["low", "Low"],
        ["medium", "Medium"], ["high", "High"]], config.thinking)),
      field("Accepted decisions per arm", input("number", config.decisions, "decisions", 1, 1000, 1)),
      field("Fixture", select("fixture", (capabilities?.fixtures ?? ["fresh"]).map(v =>
        [v, v.startsWith("saved:") ? `Saved disposable ${v.slice(6, 14)}` : v.replaceAll("_", " ")]), config.fixture)),
      field("Pace", select("speed", [["fast", "Fastest valid"], ["normal", "Normal activity pace"]], config.speed)),
      field("Arms", select("arm_count", [1, 2, 3, 4].map(n => [String(n), String(n)]), config.arms.length)));
    form.append(el("h3", "Configure experiment"), grid,
      el("p", "Choose 1–1,000 accepted decisions per arm, with at most 2,000 across all arms.", "muted"));
    const gpu = form.querySelector('select[name="device"] option[value="gpu"]');
    gpu.disabled = !capabilities?.can_clear_gpu;
    if (gpu.disabled) form.append(el("p", "GPU Start requires a local Windows Administrator clearance. Phone grants may monitor and cancel.", "muted"));
    if (config.device === "gpu" && capabilities?.can_clear_gpu) {
      const clearance = el("fieldset", undefined, "lab-clearance");
      clearance.append(el("legend", "Owner-attested GPU resource window"),
        el("p", "Calendar availability and competing-project release are owner attestations; the app still checks GPU processes, VRAM, model residency and deadlines. The daytime override changes only the time-of-day rule.", "muted"),
        field("Window ends (this computer's local time)", input("datetime-local", localDateTime(new Date(Date.now() + 2 * 3600000)), "gpu_end")),
        field("I checked relevant calendars for this window", input("checkbox", false, "calendar_checked")),
        field("Competing projects released the GPU", input("checkbox", false, "projects_released")),
        field("My own GPU activity is clear", input("checkbox", false, "owner_activity_clear")),
        field("I authorize this run outside the standard 18:00–08:00 hours", input("checkbox", false, "after_hours_override")));
      form.append(clearance);
    }
    form.elements.device.addEventListener("change", () => { readForm(); drawForm(); });
    const arms = el("div", undefined, "lab-arms");
    config.arms.forEach((arm, index) => {
      const box = el("fieldset", undefined, "lab-arm");
      box.append(el("legend", `Arm ${index + 1}`), field("Name", input("text", arm.name, `arm_${index}_name`)));
      const switches = el("div", undefined, "lab-switches");
      switches.append(field("Opportunity projection", input("checkbox", arm.opportunities, `arm_${index}_opportunities`)));
      const all = input("checkbox", SWITCHES.every(key => arm.cognitive[key]), "");
      all.addEventListener("change", () => {
        for (const key of SWITCHES) form.elements[`arm_${index}_${key}`].checked = all.checked;
      });
      switches.append(field("All cognitive workspace features", all));
      for (const key of SWITCHES) {
        const choice = input("checkbox", arm.cognitive[key], `arm_${index}_${key}`);
        choice.addEventListener("change", () => {
          all.checked = SWITCHES.every(item => form.elements[`arm_${index}_${item}`].checked);
        });
        switches.append(field(key.replaceAll("_", " "), choice));
      }
      box.append(switches, el("p", "Habituation is unavailable in this candidate; it cannot be enabled.", "muted"));
      arms.append(box);
    });
    form.append(arms);
    form.elements.arm_count.addEventListener("change", () => {
      const desired = Number(form.elements.arm_count.value);
      const current = readForm();
      while (current.arms.length < desired) current.arms.push(blankArm(`Arm ${current.arms.length + 1}`));
      current.arms.length = desired;
      drawForm();
    });
    const controls = el("div", undefined, "actions");
    controls.append(act("Check readiness", checkReadiness),
      act("Save configuration", save, "primary"), act("Duplicate saved", duplicate),
      act("Preset: 1,000 memory OFF / ON", () => {
        readForm(); config.device = capabilities?.can_clear_gpu ? "gpu" : "cpu";
        config.decisions = 1000; config.speed = "fast";
        config.arms = [blankArm("Memory OFF"), blankArm("Memory ON", true)];
        selected = undefined; drawForm();
      }),
      act("Start experiment", start, "primary"));
    form.append(controls);
    readinessPanel = el("section", undefined, "lab-readiness");
    readinessPanel.setAttribute("aria-live", "polite");
    if (readinessSnapshot) renderReadiness();
    form.addEventListener("submit", event => event.preventDefault());
    form.addEventListener("change", () => {
      start.pending = undefined; start.clearance = undefined;
      readinessSnapshot = undefined;
      clearTimeout(readinessTimer);
      if (readinessPanel) readinessPanel.replaceChildren(el("p", "Settings changed. Check readiness again.", "muted"));
    });
    prior?.replaceWith(form);
    if (!prior) root.append(readinessPanel);
    else if (readinessPanel && !readinessPanel.isConnected) form.after(readinessPanel);
  }

  function renderReadiness() {
    if (!readinessPanel) return;
    const snapshot = readinessSnapshot;
    readinessPanel.replaceChildren();
    if (!snapshot) return;
    const expired = Date.now() >= Date.parse(snapshot.expires_utc);
    clearTimeout(readinessTimer);
    if (!expired) readinessTimer = setTimeout(renderReadiness,
      Math.max(0, Date.parse(snapshot.expires_utc) - Date.now()));
    readinessPanel.append(el("h3", `Readiness · ${expired ? "STALE" : snapshot.state}`, `readiness-${expired ? "UNKNOWN" : snapshot.state.toLowerCase()}`),
      el("p", `${snapshot.summary} Checked ${new Date(snapshot.observed_utc).toLocaleTimeString()}; ` +
        (expired ? "reading expired — check again" : `refresh required by ${new Date(snapshot.expires_utc).toLocaleTimeString()}.`), "muted"));
    if (snapshot.model_profile) readinessPanel.append(el("p", `Configured profile: ${snapshot.model_profile}`, "muted"));
    const list = el("ul", undefined, "readiness-checks");
    for (const check of snapshot.checks) {
      const row = el("li", undefined, `readiness-check readiness-${check.state.toLowerCase()}`);
      row.append(el("strong", `${check.state} · ${check.name}${check.start_only ? " · verified at Start" : ""}`),
        el("span", check.summary));
      if (check.detail) row.append(el("code", typeof check.detail === "string" ? check.detail : JSON.stringify(check.detail)));
      list.append(row);
    }
    readinessPanel.append(list);
    if (snapshot.state === "READY") readinessPanel.append(el("p", "Preview only: no GPU clearance was issued, no resource reserved and no inference started. All checks are revalidated at Start.", "muted"));
  }

  async function checkReadiness() {
    readForm();
    const values = form ? new FormData(form) : new FormData();
    const endValue = values.get("gpu_end");
    const end = endValue ? new Date(String(endValue)) : null;
    const attestations = Object.fromEntries(["calendar_checked", "projects_released", "owner_activity_clear", "after_hours_override"]
      .map(key => [key, values.has(key)]));
    readinessSnapshot = await api("test-lab/readiness", {config,
      end_utc: end && !Number.isNaN(end.getTime()) ? end.toISOString() : null, attestations});
    renderReadiness();
  }

  async function save() {
    const result = await api("test-lab/config/save", {id: selected, config: readForm()});
    selected = result.id;
    await renew();
    report("Experiment configuration saved.");
  }
  async function duplicate() {
    if (!selected) throw new Error("Save a configuration before duplicating it.");
    const result = await api("test-lab/config/duplicate", {id: selected});
    selected = result.id; config = result.config; await renew();
  }
  async function start() {
    const gpuInputs = config.device === "gpu" ? new FormData(form) : null;
    let gpuRequest;
    if (gpuInputs) {
      const end = new Date(String(gpuInputs.get("gpu_end")));
      if (Number.isNaN(end.getTime())) throw new Error("Choose a valid local window end time.");
      const attestations = Object.fromEntries(["calendar_checked", "projects_released", "owner_activity_clear",
        "after_hours_override"]
        .map(key => [key, gpuInputs.has(key)]));
      if (["calendar_checked", "projects_released", "owner_activity_clear"]
          .some(key => !attestations[key])) throw new Error("Confirm all three resource checks before GPU Start.");
      gpuRequest = {end_utc: end.toISOString(), attestations};
    }
    await save();
    const requestId = start.pending ?? (start.pending = crypto.randomUUID().replaceAll("-", ""));
    if (gpuRequest && !start.clearance) start.clearance = await api("test-lab/gpu/clearance",
      {config_id: selected, request_id: requestId, ...gpuRequest});
    const result = await api("test-lab/run/start", {config_id: selected, request_id: requestId,
      ...(start.clearance ? {clearance_id: start.clearance.id} : {})});
    start.pending = undefined;
    start.clearance = undefined;
    runId = result.id; lastAction = 0;
    readinessSnapshot = undefined;
    await renew(); await pollRun();
  }
  function drawHistory() {
    history.replaceChildren(el("h3", "Saved experiments"));
    const chooser = select("saved", [["", "New configuration"], ...configs.map(item => [item.id, item.name])], selected ?? "");
    chooser.addEventListener("change", () => {
      selected = chooser.value || undefined;
      config = configs.find(item => item.id === selected) ?? initial();
      drawForm();
    });
    history.append(field("Load configuration", chooser), el("h3", "Experiment history"));
    if (!runs.length) history.append(el("p", "No experiments yet.", "muted"));
    for (const row of runs.slice(0, 15)) {
      const entry = el("div", undefined, "lab-history-entry");
      const open = act(`${row.created.slice(0, 16)} · ${row.status.state} · ${row.id.slice(0, 8)}`, async () => {
        runId = row.id; lastAction = 0; await pollRun();
      }, "subtle");
      open.dataset.runId = row.id;
      open.dataset.created = row.created.slice(0, 16);
      entry.append(open);
      if (!["starting", "running", "paused"].includes(row.status.state)) {
        entry.append(act("Delete", async () => {
          if (!confirm(`Delete experiment ${row.id.slice(0, 8)} and all its saved evidence? This cannot be undone.`)) return;
          await api(`test-lab/run/${row.id}/delete`, {});
          if (runId === row.id) {
            runId = undefined;
            status.replaceChildren(el("p", `Deleted experiment ${row.id.slice(0, 8)}.`, "muted"));
            log.replaceChildren(); comparison.replaceChildren(); downloads.replaceChildren();
          }
          await renew(false);
          report(`Deleted experiment ${row.id.slice(0, 8)} and its disposable evidence.`);
        }, "danger"));
      }
      history.append(entry);
    }
  }
  async function download(path, filename) {
    const blob = await api(`test-lab/export/${runId}/${path}`, undefined, true, true);
    const url = URL.createObjectURL(blob);
    const link = el("a"); link.href = url; link.download = filename; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function drawDownloads(state) {
    downloads.replaceChildren(el("h3", "Exports"));
    if (!runId) return;
    for (const [path, label] of [["results.json", "JSON results"], ["report.md", "Comparison report"],
      ["status.json", "Live status"], ["sha256.json", "Evidence hashes"],
      ["source_receipt.json", "Source receipt"], ["profile.json", "Model profile"],
      ["clearance_receipt.json", "Owner clearance"], ["forecast.json", "Measured forecast"],
      ["gpu_baseline.json", "GPU desktop baseline"],
      ["resources.jsonl", "Resource trace"], ["release.json", "GPU release receipt"],
      ["preflight-inference.jsonl", "Preflight inference trace"]]) {
      if (state.exports_available?.includes(path)) downloads.append(act(label, () => download(path, path)));
    }
    const count = state.arms?.length ?? (state.current_arm ? 1 : 0);
    for (let index = 1; index <= count; index++) {
      for (const [name, label] of [["actions.csv", "Action CSV"], ["inference.jsonl", "Inference trace"],
        ["actions.jsonl", "Action trace"], ["result.json", "Arm JSON"]]) {
        downloads.append(act(`Arm ${index}: ${label}`, () => download(`arm-${index}/${name}`, `arm-${index}-${name}`)));
      }
    }
  }
  function drawComparison(state) {
    comparison.replaceChildren(el("h3", "Arm comparison"));
    if (!state.arms?.length) return;
    const table = el("table");
    const headings = ["Arm", "Actions", "Journals", "Recurring themes", "Distinct passages",
      "Repeated passages", "Moves", "Environment", "Crafts", "Linked intentions", "Errors", "Wall seconds"];
    const header = el("tr");
    for (const heading of headings) header.append(el("th", heading));
    table.append(header);
    for (const arm of state.arms) {
      const metric = arm.measure ?? {};
      const row = el("tr");
      const values = [arm.arm, arm.qualified, metric.kinds?.reflect ?? 0,
        metric.topic_recurrent_journals ?? 0, metric.distinct_local_passages ?? 0,
        metric.repeated_local_passages ?? 0, metric.kinds?.move ?? 0,
        metric.unique_environment_interactions ?? 0, metric.kinds?.craft ?? 0,
        metric.linked_completed_intentions ?? 0, Object.values(metric.failure_counts ?? {}).reduce((a, b) => a + b, 0),
        arm.wall_seconds];
      for (const value of values) row.append(el("td", String(value)));
      table.append(row);
    }
    comparison.append(table);
  }
  async function command(action) {
    if (!runId) return;
    if (action === "emergency-stop" && !confirm("Stop only the Test Lab worker immediately? Partial files will remain.")) return;
    await api(`test-lab/run/${runId}/${action}`, {});
    await pollRun();
  }
  async function pollRun() {
    if (!runId) return;
    const state = await api(`test-lab/status/${runId}`);
    const historyRow = [...history.querySelectorAll("[data-run-id]")].find(row => row.dataset.runId === runId);
    if (historyRow) historyRow.textContent = `${historyRow.dataset.created} · ${state.state} · ${runId.slice(0, 8)}`;
    const current = state.current_arm ?? state.arms?.length ?? 1;
    const percent = state.requested ? Math.round(100 * (state.completed ?? 0) / state.requested) : 0;
    status.replaceChildren(el("h3", `Run ${runId.slice(0, 8)} · ${state.state}`),
      el("p", `Arm ${current} · ${state.completed ?? 0}/${state.requested ?? "?"} accepted (${percent}%) · ` +
        `${Math.max(0, (state.requested ?? 0) - (state.completed ?? 0) +
          Math.max(0, (state.config?.arms?.length ?? 1) - current) * (state.requested ?? 0))} remaining in run`),
      el("p", `Activity: ${state.resident_activity ?? "Awaiting inference"}`),
      el("p", `Wall ${Math.round(state.wall_seconds ?? 0)}s · simulated ${Math.round(state.simulated_seconds ?? 0)}s · ` +
        (["running", "starting", "paused"].includes(state.state) && state.estimated_remaining_seconds != null ?
          `estimated finish ${new Date(Date.now() + state.estimated_remaining_seconds * 1000).toLocaleTimeString()} ` +
          `(${Math.round(state.estimated_remaining_seconds)}s remaining)` : "finished")),
      el("p", `Inference ${state.last_latency_seconds ?? "—"}s · ${state.tokens_per_second ?? "—"} tokens/s`),
      el("p", `CPU ${state.resources?.cpu_percent ?? "—"}% · RAM ${state.resources?.ram_percent ?? "—"}% · GPU ${state.resources?.gpu_percent ?? "—"}% · VRAM ${state.resources?.vram_used_mib ?? "—"} MiB`),
      el("p", `Source ${state.source_sha256?.slice(0, 12) ?? "—"} · fixture ${state.fixture_sha256?.slice(0, 12) ?? "—"} · config ${state.config_sha256?.slice(0, 12) ?? "—"} · GPU receipt ${state.clearance?.id?.slice(0, 12) ?? "none"}`),
      state.error ? el("p", state.error, "diagnostic") : el("p", "Disposable world only.", "muted"));
    const controls = el("div", undefined, "actions");
    if (["running", "paused", "starting"].includes(state.state)) controls.append(
      act("Pause", () => command("pause")), act("Resume", () => command("resume")),
      act("Cancel", () => command("cancel")), act("Emergency stop", () => command("emergency-stop"), "danger"));
    status.append(controls);
    if (state.current_arm && state.current_arm !== pollRun.lastArm) { log.replaceChildren(); lastAction = 0; }
    pollRun.lastArm = state.current_arm;
    if (state.current_arm && ["running", "paused", "COMPLETE", "CANCELLED", "BLOCKED"].includes(state.state)) {
      const tail = await api(`test-lab/actions/${runId}/${state.current_arm}?after=${lastAction}`);
      for (const row of tail.actions) {
        log.append(el("li", `#${row.event_id} · ${row.kind} · ${row.summary}`));
        lastAction = Math.max(lastAction, row.event_id);
      }
    }
    drawDownloads(state);
    drawComparison(state);
    const recorded = runs.find(row => row.id === runId);
    if (recorded && recorded.status.state !== state.state) {
      recorded.status = state;
      drawHistory();
    }
  }

  async function renew(autoSelect = true) {
    capabilities = await api("test-lab/capabilities");
    [{configs}, {runs}] = await Promise.all([api("test-lab/configs"), api("test-lab/runs")]);
    if (!root.firstChild) {
      root.append(el("h2", "WATCHTOWER Test Lab"),
        el("p", "Compare disposable residents without changing any saved world.", "muted"));
      history = el("div", undefined, "lab-history"); status = el("div", undefined, "lab-status");
      log = el("ol", undefined, "lab-log"); downloads = el("div", undefined, "lab-downloads");
      comparison = el("div", undefined, "lab-comparison");
      root.append(history, form = el("form"), status, comparison, el("h3", "Live actions"), log, downloads);
      drawForm();
    } else { readForm(); drawForm(); }
    drawHistory();
    if (autoSelect && !runId && runs.length) runId = runs[0].id;
    if (runId) await pollRun();
  }
  setInterval(() => {
    if (root.isConnected && runId) pollRun().catch(error => report(error.message));
  }, 2000);
  return {root, renew};
}
