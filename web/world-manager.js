function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function action(label, callback, css = "") {
  const element = node("button", label, css);
  element.type = "button";
  element.addEventListener("click", callback);
  return element;
}

function field(label, input) {
  const wrapper = node("label", label);
  input.setAttribute("aria-label", label);
  wrapper.append(input);
  return wrapper;
}

function input(type, value = "") {
  const element = node("input");
  element.type = type;
  element.value = value;
  return element;
}

function select(options, selected) {
  const element = node("select");
  for (const [value, label] of options) {
    const option = node("option", label);
    option.value = value;
    option.selected = value === selected;
    element.append(option);
  }
  return element;
}

const SWITCHES = ["memory", "working", "procedural", "curiosity", "interests", "intentions", "learning"];
const DEFAULT_MODEL = "qwen3.8:27b";
const DEFAULT_SETTINGS = {context: 4096, tokens: 640, temperature: 0.65, thinking: false,
  interval: 11, timeout: 120, retries: 1, inference_priority: 0};
const OFF = Object.fromEntries(SWITCHES.map(key => [key, false]));
const ON = Object.fromEntries(SWITCHES.map(key => [key, true]));

export function createWorldManager(api, {report, reload}) {
  const root = node("section");
  let current, models = [], working = false, selectedProfileId = "", selectedProfile = null;
  let featureInputs = {}, fields = {}, templateReview = null;

  async function update(button, command, payload) {
    if (working || !current?.available) return;
    working = true;
    if (button) button.disabled = true;
    try {
      const result = await api("admin/world-manager/" + command, {
        world: current.current, revision: current.revision, ...payload,
      });
      if (result.cutover) {
        reload({
          restart: "Simulation restarted.",
          restore: "Checkpoint restored. The preceding state has its own checkpoint.",
          fresh: "Fresh world selected. The previous world is archived.",
          switch: "World resumed.",
        }[result.cutover]);
        return result;
      }
      if (result.profile) {
        templateReview = result;
        paint();
        return result;
      }
      if (result.config) return result;
      current = {...result, available: true};
      paint();
      if (selectedProfile) setDraft(selectedProfile, selectedProfileId);
      report(command === "checkpoint" ? "Checkpoint verified and saved." :
        command === "rename" ? "World name updated." :
        command === "profile-save" ? "Startup profile saved." :
        command === "delete" ? "The selected disposable world was deleted." :
        command === "behavior" ? "Journal allowance updated." : "Separate world created.");
      return result;
    } catch (error) {
      report(error.message);
      if (error.message.includes("previous world")) reload(error.message);
    } finally {
      working = false;
      if (button) button.disabled = false;
    }
  }

  function currentProfileData() {
    return {
      version: 1,
      name: fields.profileName?.value.trim() || "Custom",
      cognitive: Object.fromEntries(SWITCHES.map(key => [key, featureInputs[key]?.checked === true])),
      model: fields.model?.value || current?.model || DEFAULT_MODEL,
      correspondence: fields.profileCorrespondence?.value || "home_terminal",
      model_settings: {
        context: Number(fields.context?.value ?? DEFAULT_SETTINGS.context),
        tokens: Number(fields.tokens?.value ?? DEFAULT_SETTINGS.tokens),
        temperature: Number(fields.temperature?.value ?? DEFAULT_SETTINGS.temperature),
        thinking: fields.thinking?.value === "false" ? false : (fields.thinking?.value || false),
        interval: Number(fields.interval?.value ?? DEFAULT_SETTINGS.interval),
        timeout: Number(fields.timeout?.value ?? DEFAULT_SETTINGS.timeout),
        retries: Number(fields.retries?.value ?? DEFAULT_SETTINGS.retries),
        inference_priority: Number(fields.inferencePriority?.value ?? DEFAULT_SETTINGS.inference_priority),
      },
      provenance: selectedProfile?.provenance || {kind: "owner"},
    };
  }

  function setDraft(profile, id = "") {
    selectedProfile = profile;
    selectedProfileId = id;
    if (!fields.profileName) return;
    fields.profileName.value = profile.name || "Custom";
    for (const key of SWITCHES) featureInputs[key].checked = profile.cognitive?.[key] === true;
    const model = profile.model || current?.model || DEFAULT_MODEL;
    if (![...fields.model.options].some(item => item.value === model)) {
      fields.model.add(new Option(model + " (configured)", model));
    }
    fields.model.value = model;
    const settings = profile.model_settings || current?.model_settings || DEFAULT_SETTINGS;
    fields.context.value = settings.context ?? DEFAULT_SETTINGS.context;
    fields.tokens.value = settings.tokens ?? DEFAULT_SETTINGS.tokens;
    fields.temperature.value = settings.temperature ?? DEFAULT_SETTINGS.temperature;
    fields.thinking.value = String(settings.thinking ?? false);
    fields.interval.value = settings.interval ?? DEFAULT_SETTINGS.interval;
    fields.timeout.value = settings.timeout ?? DEFAULT_SETTINGS.timeout;
    fields.retries.value = settings.retries ?? DEFAULT_SETTINGS.retries;
    fields.inferencePriority.value = settings.inference_priority ?? DEFAULT_SETTINGS.inference_priority;
    if (fields.profileCorrespondence) fields.profileCorrespondence.value = profile.correspondence || "home_terminal";
  }

  function worldCard(world) {
    const card = node("article", undefined, "archive-book world-manager-world");
    card.append(node("h4", world.name), node("p", [
      world.selected ? "Selected" : world.archived ? "Archived" : "Saved",
      (world.classification || "permanent").toUpperCase(),
      world.resident || "Awaiting awakening",
      world.available ? world.last_activity : "Unavailable",
    ].filter(Boolean).join(" · "), "muted"),
    node("p", "Created " + (world.created || "unknown") + " · Last event " + (world.last_event || "none recorded"), "muted"));
    if (world.starting_hash) card.append(node("p", "Matched start SHA-256: " + world.starting_hash, "muted"));
    const letter = world.startup_parameters?.welcome_letter;
    card.append(node("p", letter ? `Welcome letter ${letter.enabled ? "on" : "off"} · version ${letter.letter_version}` :
      "Welcome letter not configured (legacy world)", "muted"));
    if (!world.selected && world.available) {
      card.append(action("Resume " + world.name, event => update(event.currentTarget, "switch", {target: world.id})));
      card.append(node("p", "World ID: " + world.id, "muted"));
    }
    if (!world.selected && world.classification === "test" && world.managed) {
      card.append(action("Delete test world", event => {
        if (confirm(`Permanently delete TEST world “${world.name}” (${world.id}) and its local data? This cannot be undone.`)) {
          update(event.currentTarget, "delete", {target: world.id, confirm: true});
        }
      }, "danger"));
    }
    return card;
  }

  function profileWorkspace() {
    const section = node("div", undefined, "world-manager-profile");
    section.append(node("h3", "New-world startup profile"),
      node("p", "Profiles apply only when creating a new world. Existing worlds keep their saved model and cognition settings.", "muted"));
    const presets = select([["custom", "Custom"], ...current.profiles.map(item => [item.id, item.name])], selectedProfileId || "custom");
    presets.addEventListener("change", () => {
      const profile = current.profiles.find(item => item.id === presets.value);
      if (profile) selectedProfile = profile;
      else selectedProfile = {name: "Custom", cognitive: OFF, model: current.model, model_settings: current.model_settings};
      selectedProfileId = profile?.id || "";
      paint();
      setDraft(selectedProfile, selectedProfileId);
    });
    section.append(field("Preset or saved profile", presets));

    const name = input("text", selectedProfile?.name || "Custom");
    name.maxLength = 64;
    fields.profileName = name;
    section.append(field("Profile name", name));
    const profileCorrespondence = select([["disabled", "Disabled"], ["home_terminal", "Home terminal"],
      ["portable", "Portable"]], selectedProfile?.correspondence || "home_terminal");
    fields.profileCorrespondence = profileCorrespondence;
    profileCorrespondence.addEventListener("change", () => {
      selectedProfileId = ""; presets.value = "custom";
      if (selectedProfile?.provenance?.kind === "built-in" || selectedProfile?.provenance?.kind === "test-lab-template") {
        selectedProfile = {...selectedProfile, provenance: {kind: "owner"}};
      }
    });
    section.append(field("New-world correspondence", profileCorrespondence));
    const checks = node("div", undefined, "fields world-manager-cognitive");
    for (const key of SWITCHES) {
      const box = input("checkbox");
      featureInputs[key] = box;
      box.addEventListener("change", () => { selectedProfileId = ""; presets.value = "custom";
        if (selectedProfile?.provenance?.kind === "built-in" || selectedProfile?.provenance?.kind === "test-lab-template") {
          selectedProfile = {...selectedProfile, provenance: {kind: "owner"}};
        }
      });
      const label = field(key[0].toUpperCase() + key.slice(1), box);
      checks.append(label);
    }
    section.append(node("h4", "Cognitive features"), checks,
      node("p", "Habituation is unavailable and remains off. Opportunity projection is a separate Test Lab setting and is not part of resident startup profiles.", "muted"));

    const modelChoices = models.length ? models : [[current.model || DEFAULT_MODEL, current.model || DEFAULT_MODEL]];
    const model = select(modelChoices.map(item => Array.isArray(item) ? item : [item, item]), current.model || DEFAULT_MODEL);
    fields.model = model;
    const modelSettings = node("div", undefined, "fields");
    const context = input("number", DEFAULT_SETTINGS.context); context.min = "4096"; context.max = "65536"; context.step = "1024";
    const tokens = input("number", DEFAULT_SETTINGS.tokens); tokens.min = "192"; tokens.max = "1600"; tokens.step = "1";
    const temperature = input("number", DEFAULT_SETTINGS.temperature); temperature.min = "0"; temperature.max = "2"; temperature.step = ".01";
    const thinking = select([["false", "Off"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]], "false");
    const interval = input("number", DEFAULT_SETTINGS.interval); interval.min = "2"; interval.max = "600"; interval.step = "1";
    const timeout = input("number", DEFAULT_SETTINGS.timeout); timeout.min = "5"; timeout.max = "300"; timeout.step = "1";
    const retries = input("number", DEFAULT_SETTINGS.retries); retries.min = "0"; retries.max = "2"; retries.step = "1";
    const inferencePriority = input("number", DEFAULT_SETTINGS.inference_priority); inferencePriority.min = "-1000"; inferencePriority.max = "1000"; inferencePriority.step = "1";
    fields.context = context; fields.tokens = tokens; fields.temperature = temperature; fields.thinking = thinking;
    fields.interval = interval; fields.timeout = timeout; fields.retries = retries; fields.inferencePriority = inferencePriority;
    for (const control of [name, model, context, tokens, temperature, thinking, interval, timeout, retries, inferencePriority]) {
      const markCustom = () => {
        selectedProfileId = ""; presets.value = "custom";
        if (selectedProfile?.provenance?.kind === "built-in" || selectedProfile?.provenance?.kind === "test-lab-template") {
          selectedProfile = {...selectedProfile, provenance: {kind: "owner"}};
        }
      };
      control.addEventListener("input", markCustom);
      control.addEventListener("change", markCustom);
    }
    modelSettings.append(field("Installed local Ollama model", model), field("Context tokens", context),
      field("Output tokens", tokens), field("Temperature", temperature), field("Thinking mode", thinking),
      field("Decision interval in seconds", interval), field("Inference timeout in seconds", timeout),
      field("Inference retries", retries), field("Inference priority · higher values are scheduled first", inferencePriority));
    section.append(node("h4", "Model settings · independent of cognition"), modelSettings,
      node("p", "Model choices come from the local Ollama inventory. A selected model must support the chosen thinking mode when inference begins.", "muted"));

    section.append(action("Save startup profile", async event => {
      const profile = currentProfileData();
      const isBuiltIn = selectedProfile?.provenance?.kind === "built-in";
      const editableId = isBuiltIn ? "" : selectedProfileId;
      if (isBuiltIn) profile.provenance = {kind: "owner"};
      const result = await update(event.currentTarget, "profile-save", {profile: {...profile, id: editableId || undefined}});
      if (result) {
        selectedProfileId = result.profile_id || selectedProfileId;
        selectedProfile = result.profiles.find(item => item.id === selectedProfileId) || profile;
        paint();
        setDraft(selectedProfile, selectedProfileId);
      }
    }));
    section.append(action("Export selected world's settings for Test Lab", async event => {
      const result = await update(event.currentTarget, "profile-export", {});
      if (!result?.config) return;
      const url = URL.createObjectURL(new Blob([JSON.stringify(result.config, null, 2)],
        {type: "application/json"}));
      const link = node("a"); link.href = url;
      link.download = `yggdrasil-test-lab-${result.source_world.slice(0, 8)}.json`;
      link.click(); setTimeout(() => URL.revokeObjectURL(url), 30000);
      report("Exported model and cognition settings only. Import this JSON in Test Lab Configure.");
    }));

    const labRun = input("text"); labRun.placeholder = "Completed Test Lab run ID"; labRun.maxLength = 32;
    const arm = input("number"); arm.min = "1"; arm.max = "4"; arm.value = "1";
    section.append(node("h4", "Review a Test Lab profile template"),
      node("p", "Only validated cognition and model settings are imported. Experiment state, resident identity, memories, actions, and fixture databases are excluded.", "muted"),
      field("Experiment ID", labRun), field("Arm number", arm),
      action("Review completed experiment", event => update(event.currentTarget, "profile-template-preview",
        {run_id: labRun.value.trim(), arm: Number(arm.value) - 1})));
    if (templateReview) {
      const card = node("article", undefined, "archive-book");
      card.append(node("h4", "Owner review required: " + templateReview.source.run_name),
        node("p", `Run ${templateReview.source.run_id} · Arm ${templateReview.source.arm} · ${templateReview.source.device} · ${templateReview.source.model}`),
        node("p", "Fixture SHA-256: " + templateReview.source.fixture_sha256),
        node("pre", JSON.stringify(templateReview.profile, null, 2)));
      const templateName = input("text", templateReview.profile.name);
      templateName.maxLength = 64;
      card.append(field("Startup profile name", templateName));
      card.append(action("Save reviewed settings as a profile", async event => {
        if (confirm("Save only the displayed model and cognition settings as a startup profile? No experiment data or resident records will be copied.")) {
          const profile = {...templateReview.profile, name: templateName.value};
          await update(event.currentTarget, "profile-save", {profile});
        }
      }, "primary"));
      section.append(card);
    }
    return section;
  }

  function paint() {
    root.replaceChildren(node("h3", "World Launcher"));
    if (!current?.available) {
      root.append(node("p", current ? "World Launcher is unavailable on this backend." : "Loading saved worlds…", "muted"));
      return;
    }
    const selected = current.worlds.find(world => world.selected);
    root.append(node("p", "Persistent worlds are separate from disposable Test Lab experiments. Resume is safe and does not reset resident records.", "muted"),
      node("h4", "Selected world: " + selected.name),
      node("p", `${selected.resident || "Awaiting awakening"} · Last activity ${selected.last_activity || "not recorded"} · Profile ${current.current_profile?.name || "Legacy / owner-configured"}`, "muted"),
      profileWorkspace());

    const journal = current.journal || {};
    const journalLimit = input("number", current.behavior?.journal_limit ?? 10);
    journalLimit.min = "0"; journalLimit.max = "1000"; journalLimit.step = "1";
    const unlimited = input("checkbox"); unlimited.checked = current.behavior?.journal_limit === null;
    journalLimit.disabled = unlimited.checked;
    unlimited.addEventListener("change", () => { journalLimit.disabled = unlimited.checked; });
    const usage = journal.limit === null ? "Unlimited" :
      `${journal.used ?? "Unknown"}/${journal.limit ?? "Unknown"} completed entries in the rolling world hour`;
    const minutes = journal.next_tick == null ? "" :
      ` · Next available in ${Math.max(0, Math.ceil((journal.next_tick - current.world_tick) / 60))} world minutes`;
    root.append(node("h3", "Resident journal allowance"), node("p", usage + minutes, "muted"),
      field("Completed entries per rolling 60 world minutes", journalLimit),
      field("Unlimited journal entries", unlimited),
      action("Apply journal allowance", event => update(event.currentTarget, "behavior",
        {limit: unlimited.checked ? null : Number(journalLimit.value)})));
    const currentCorrespondence = select([["disabled", "Disabled"], ["home_terminal", "Home terminal"],
      ["portable", "Portable"]], current.correspondence || "home_terminal");
    root.append(node("h3", "Resident correspondence availability"),
      field("Effective correspondence mode", currentCorrespondence),
      action("Apply correspondence mode", event => update(event.currentTarget, "correspondence",
        {mode: currentCorrespondence.value})));

    const checkpoint = input("text"); checkpoint.maxLength = 64;
    const save = node("div", undefined, "fields");
    save.append(node("h3", "Checkpoints"), field("Checkpoint name", checkpoint),
      action("Save checkpoint", event => update(event.currentTarget, "checkpoint", {name: checkpoint.value})));
    if (current.checkpoints.length) {
      const chooser = select(current.checkpoints.map(item => [item.id, item.name + " · " + item.created]), current.checkpoints[0].id);
      const preview = node("p", undefined, "muted");
      const showPreview = () => {
        const item = current.checkpoints.find(entry => entry.id === chooser.value);
        preview.textContent = item ? `${item.resident || "Awaiting awakening"} · ${item.created}` : "Checkpoint unavailable.";
      };
      chooser.addEventListener("change", showPreview); showPreview();
      save.append(field("Saved checkpoint", chooser), preview, action("Restore checkpoint", event => {
        const item = current.checkpoints.find(entry => entry.id === chooser.value);
        if (item && confirm(`Restore ${item.name}? A verified checkpoint of the current world will be saved first.`)) {
          update(event.currentTarget, "restore", {checkpoint: chooser.value, confirm: true});
        }
      }, "danger"));
    }
    root.append(save, node("h3", "Resume an existing world"), ...current.worlds.map(worldCard));
    const history = node("div", undefined, "world-lab-events");
    for (const event of current.world_events || []) {
      history.append(node("p", `${event.utc || "Time unavailable"} · ${event.origin || "Unknown"} · ` +
        `${event.kind || "Unknown action"} · ${event.display || event.summary || "No recorded result"}`, "world-lab-event"));
    }
    root.append(node("h3", "Selected world events"), history.childElementCount ? history :
      node("p", "No events recorded for this world.", "muted"));
    const inventory = current.content_inventory || {};
    const details = node("details");
    details.append(node("summary", `World content · ${inventory.library?.length ?? "?"} books · ` +
      `${inventory.places?.length ?? "?"} places · ${inventory.objects?.length ?? "?"} objects`));
    for (const [title, items] of [["Books", inventory.library], ["Places", inventory.places], ["Objects and tools", inventory.objects]]) {
      details.append(node("h4", title));
      for (const item of items || []) details.append(node("p", `${item.title || item.name} · ${item.subject || item.place || item.id}`, "muted"));
    }
    root.append(details);

    const name = input("text"); name.maxLength = 64; name.placeholder = "New world name";
    const welcomeLetter = input("checkbox"); welcomeLetter.checked = true;
    welcomeLetter.id = "welcome-letter";
    const terrain = select([["new", "Generate a new seed"], ["reuse", "Reuse the selected world's seed"], ["custom", "Enter a seed"]], "new");
    const seed = input("number"); seed.min = "0"; seed.max = "4294967295"; seed.step = "1";
    const seedField = field("Terrain seed", seed); seedField.hidden = true;
    terrain.addEventListener("change", () => { seedField.hidden = terrain.value !== "custom"; });
    const parameters = () => ({name: name.value, terrain: terrain.value,
      ...(terrain.value === "custom" && seed.value !== "" ? {seed: Number(seed.value)} : {}),
      profile: currentProfileData(), ...(selectedProfileId ? {profile_id: selectedProfileId} : {}),
      welcome_letter: welcomeLetter.checked, correspondence: currentProfileData().correspondence});
    const environment = select([["midgard", "Midgard · current supported environment"]], "midgard");
    environment.disabled = true;
    root.append(node("h3", "Create a fresh world"),
      node("p", "A fresh world receives a new world ID and starts without inherited memories. Existing world files are preserved.", "muted"),
      field("World name", name), field("Starting environment", environment),
      node("p", "Only Midgard is available in this release. The seed controls the generated terrain within it.", "muted"),
      field("Terrain seed policy", terrain), seedField,
      field("Include Matthew's welcome letter on first awakening", welcomeLetter),
      action("Create test world", event => {
        if (confirm(`Create isolated TEST world “${name.value.trim()}”?`)) {
          update(event.currentTarget, "create", {...parameters(), classification: "test", confirm: true});
        }
      }),
      action("Create matched test pair", event => {
        if (confirm(`Create two isolated TEST worlds with the same starting state named “${name.value.trim()}”?`)) {
          const {terrain: ignoredTerrain, seed: ignoredSeed, ...shared} = parameters();
          update(event.currentTarget, "create-matched", {...shared, count: 2, confirm: true});
        }
      }),
      action("Create separate world", event => {
        if (confirm(`Create a separate persistent world named “${name.value.trim()}” using ${currentProfileData().name}? Welcome letter: ${welcomeLetter.checked ? "on" : "off"}.`)) {
          update(event.currentTarget, "create", {...parameters(), classification: "permanent", confirm: true});
        }
      }),
      action("Start fresh and archive selected world", event => {
        if (confirm(`Archive ${selected.name} and switch to a fresh world named “${name.value.trim()}”? The current world remains recoverable. Welcome letter: ${welcomeLetter.checked ? "on" : "off"}.`)) {
          update(event.currentTarget, "fresh", {...parameters(), confirm: true});
        }
      }, "danger"),
      node("h3", "Clone world"),
      node("p", "BLOCKED: cloning would duplicate resident-authored identity and event lineage. This version does not yet provide a consistent snapshot plus lineage remapping, so no file copy is attempted.", "muted"),
      action("Clone selected world (unavailable)", () => {}, "", true));

    const rename = input("text", selected.name); rename.maxLength = 64;
    root.append(field("Selected world name", rename),
      action("Rename selected world", event => update(event.currentTarget, "rename", {name: rename.value})));
  }

  return {root, renew: async () => {
    try {
      const [state, inventory] = await Promise.all([api("world-manager"), api("models")]);
      current = {...state, available: true};
      models = inventory?.reachable ? inventory.models.map(name => [name, name]) : [];
      if (!selectedProfile) {
        const preset = current.profiles.find(item => item.name === "Full Cognitive Workspace");
        setDraft(preset || {name: "Custom", cognitive: ON, model: current.model,
          model_settings: current.model_settings || DEFAULT_SETTINGS}, preset?.id || "");
      } else {
        // Refresh metadata without replacing the editable profile draft.
        const model = fields.model?.value;
        if (model && !models.some(item => item[0] === model)) models.unshift([model, model + " (configured)"]);
      }
      paint();
      if (selectedProfile) setDraft(selectedProfile, selectedProfileId);
    } catch (error) {
      current = {available: false};
      paint();
      report(error.message);
    }
  }};
}
