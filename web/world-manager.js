function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function action(label, callback, css = "") {
  const button = node("button", label, css);
  button.type = "button";
  button.addEventListener("click", callback);
  return button;
}

function field(label, input) {
  const wrapper = node("label", label);
  input.setAttribute("aria-label", label);
  wrapper.append(input);
  return wrapper;
}

function input(type) {
  const box = node("input");
  box.type = type;
  return box;
}

function timestamp(value) {
  return value ? new Date(value).toLocaleString() : "No recorded activity";
}

export function createWorldManager(api, {report, reload}) {
  const root = node("section");
  let current, working = false;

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
          fresh: "New world selected. The previous world is archived.",
          switch: "World selected.",
        }[result.cutover]);
        return;
      }
      current = {...result, available: true};
      paint();
      report(command === "checkpoint" ? "Checkpoint verified and saved." :
        command === "rename" ? "World name updated." : "Separate world created.");
    } catch (error) {
      report(error.message);
      if (error.message.includes("previous world")) reload(error.message);
    } finally {
      working = false;
      if (button) button.disabled = false;
    }
  }

  function worldCard(world) {
    const card = node("article", undefined, "archive-book");
    card.append(node("h4", world.name), node("p", [
      world.selected ? "Selected" : world.archived ? "Archived" : "Saved",
      world.resident || "Awaiting awakening",
      world.available ? world.last_activity : "Unavailable",
    ].filter(Boolean).join(" · "), "muted"),
    node("p", "Created " + timestamp(world.created) + " · " + timestamp(world.last_event), "muted"));
    if (!world.selected && world.available) {
      card.append(action("Switch to " + world.name, event => update(event.currentTarget, "switch", {target: world.id})));
    }
    return card;
  }

  function paint() {
    root.replaceChildren(node("h3", "World Manager"));
    if (!current?.available) {
      root.append(node("p", current ? "World Manager is unavailable on this backend." : "Loading saved worlds…", "muted"));
      return;
    }
    const selected = current.worlds.find(world => world.selected);
    root.append(node("p", selected.name + " · Terrain seed " + current.terrain_seed, "muted"));
    root.append(action("Restart simulation", event => update(event.currentTarget, "restart", {}), "primary"));

    const checkpoint = input("text");
    checkpoint.maxLength = 64;
    const save = node("div", undefined, "fields");
    save.append(node("h3", "Checkpoints"), field("Checkpoint name", checkpoint),
      action("Save checkpoint", event => update(event.currentTarget, "checkpoint", {name: checkpoint.value})));
    if (current.checkpoints.length) {
      const chooser = node("select");
      for (const item of current.checkpoints) {
        const option = node("option", item.name + " · " + timestamp(item.created));
        option.value = item.id;
        chooser.append(option);
      }
      const preview = node("p", undefined, "muted");
      const item = () => current.checkpoints.find(entry => entry.id === chooser.value);
      const showPreview = () => {
        const selected = item();
        preview.textContent = (selected.resident || "Awaiting awakening") + " · " + timestamp(selected.created);
      };
      chooser.addEventListener("change", showPreview);
      showPreview();
      save.append(field("Saved checkpoint", chooser), preview, action("Restore checkpoint", event => {
        if (confirm("Restore " + item().name + "? A verified checkpoint of the current world will be saved first.")) {
          update(event.currentTarget, "restore", {checkpoint: chooser.value, confirm: true});
        }
      }, "danger"));
    }
    root.append(save, node("h3", "Saved worlds"), ...current.worlds.map(worldCard));
    const worldName = input("text");
    worldName.maxLength = 64;
    const terrain = node("select");
    for (const [key, display] of [["new", "Generate a new seed"], ["reuse", "Reuse the current seed"], ["custom", "Enter a seed"]]) {
      const option = node("option", display);
      option.value = key;
      terrain.append(option);
    }
    const seed = input("number");
    seed.min = "0";
    seed.max = "4294967295";
    seed.step = "1";
    const seedField = field("Terrain seed", seed);
    seedField.hidden = true;
    terrain.addEventListener("change", () => { seedField.hidden = terrain.value !== "custom"; });
    const welcomeTrail = input("checkbox");
    const parameters = () => {
      const result = {name: worldName.value, terrain: terrain.value, welcome_trail: welcomeTrail.checked};
      if (terrain.value === "custom" && seed.value !== "") result.seed = Number(seed.value);
      return result;
    };
    const options = node("div", undefined, "fields");
    options.append(node("h3", "Create or start fresh"), field("World name", worldName), field("Terrain", terrain), seedField,
      field("Include owner welcome notes in this new world", welcomeTrail),
      action("Create another world", event => update(event.currentTarget, "create", parameters())),
      action("Start fresh and archive current world", event => {
        if (confirm("Archive " + selected.name + " and select a new world with its own awakening?")) {
          update(event.currentTarget, "fresh", {...parameters(), confirm: true});
        }
      }, "danger"));
    root.append(options);
    const rename = input("text");
    rename.maxLength = 64;
    rename.value = selected.name;
    root.append(field("Selected world name", rename),
      action("Rename selected world", event => update(event.currentTarget, "rename", {name: rename.value})));
  }

  return {root, renew: async () => {
    try {
      current = await api("world-manager");
      paint();
    } catch (error) {
      report(error.message);
    }
  }};
}
