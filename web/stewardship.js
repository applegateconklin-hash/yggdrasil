// Local administrator controls for approved additions to the world.
export function createStewardship({node, append, button, api, report}) {
  const root = node("section", undefined, "stewardship");
  const queue = node("div");
  const notices = node("div");
  const kindSelect = node("select");
  const parcel = node("select");
  const operation = node("select");
  const kinds = {
    plant: {flower: "Flower", tree: "Tree"},
    place: {bench: "Bench", birdhouse: "Birdhouse", stone_marker: "Stone marker"},
    gift: {wood: "Wood", stone: "Stone", flower_seeds: "Flower seeds", tree_seeds: "Tree seeds"},
    note: {},
  };

  function options(control, values, selected) {
    control.replaceChildren(...Object.entries(values).map(([key, text]) => {
      const option = node("option", text); option.value = key; return option;
    }));
    if (selected && Object.hasOwn(values, selected)) control.value = selected;
  }

  function field(label, name, {type = "text", maxLength, value, multiline = false} = {}) {
    const input = node(multiline ? "textarea" : "input");
    if (!multiline) input.type = type;
    if (multiline) input.rows = 4;
    input.name = name;
    input.required = true;
    if (maxLength) input.maxLength = maxLength;
    if (value !== undefined) input.value = value;
    if (type === "number") input.step = "any";
    return append(node("label", label), input);
  }

  const form = node("form", undefined, "fields");
  const x = field("World x", "x", {type: "number", value: -430});
  const y = field("World y", "y", {type: "number", value: 1087});
  const coordinates = append(node("div", undefined, "grid-fields"), x, y);
  const chosenKind = append(node("label", "Item"), kindSelect);
  const noteFields = append(node("div", undefined, "fields"), field("Note title", "title", {maxLength: 100}),
    field("Note text", "body", {maxLength: 1000, multiline: true}));
  const units = field("Units", "units", {type: "number", value: 2});
  units.lastChild.min = 1; units.lastChild.max = 8; units.lastChild.step = 1;
  kindSelect.name = "kind"; parcel.name = "parcel";
  options(operation, {plant: "Plant", place: "Place an object", note: "Leave a note", gift: "Leave a supply gift"});
  options(parcel, {"west-clearing": "Moss Clearing", garden: "Fern Garden"});
  const submit = node("button", "Apply to parcel", "primary"); submit.type = "submit";
  form.append(append(node("label", "Action"), operation), append(node("label", "Parcel"), parcel), coordinates,
    chosenKind, noteFields, units, submit);

  function showFields() {
    const mode = operation.value;
    options(kindSelect, kinds[mode], kindSelect.value);
    chosenKind.hidden = mode === "note";
    kindSelect.disabled = mode === "note";
    noteFields.hidden = mode !== "note";
    for (const input of noteFields.querySelectorAll("input,textarea")) input.disabled = noteFields.hidden;
    units.hidden = mode !== "gift";
    units.lastChild.disabled = units.hidden;
  }
  showFields();
  operation.addEventListener("change", showFields);
  parcel.addEventListener("change", () => {
    x.lastChild.value = parcel.value === "garden" ? 393 : -430;
    y.lastChild.value = parcel.value === "garden" ? 628 : 1087;
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    for (const key of ["x", "y", "units"]) if (key in data) data[key] = Number(data[key]);
    submit.disabled = true;
    try {
      await api("admin/steward/" + operation.value, data);
      report("World change saved.");
      await update();
    } catch (error) { report(error.message); }
    finally { submit.disabled = false; }
  });

  const library = node("form", undefined, "fields");
  const add = node("button", "Add library work", "primary"); add.type = "submit";
  library.append(field("Work title", "title", {maxLength: 100}), field("Subject", "subject", {maxLength: 60}),
    field("Source or author", "provenance", {maxLength: 200}), field("License or permission", "license", {maxLength: 120}),
    field("Approved text", "body", {maxLength: 4600, multiline: true}), add);
  library.addEventListener("submit", async event => {
    event.preventDefault();
    add.disabled = true;
    try {
      await api("admin/steward/library", Object.fromEntries(new FormData(library)));
      library.reset();
      report("Library work added.");
    } catch (error) { report(error.message); }
    finally { add.disabled = false; }
  });

  root.append(node("h3", "Stewardship"), node("p", "Place small additions in the garden or the cleared parcel.", "muted"),
    form, notices, queue, node("h3", "Approved library additions"), library);

  async function update() {
    const data = await api("stewardship");
    if (!root.isConnected) return;
    const pending = data.proposals.filter(item => item.status === "pending");
    queue.replaceChildren(node("h3", "Building proposals"));
    if (!data.proposals.length) queue.append(node("p", "No proposals yet.", "muted"));
    for (const proposal of data.proposals) {
      const details = append(node("article", undefined, "letter"), node("h4", proposal.title),
        node("p", proposal.kind + " · " + proposal.status, "muted"), node("p", proposal.body, "mail-body"));
      if (pending.includes(proposal)) {
        for (const [label, decision] of [["Approve for planning", "approved"], ["Decline", "declined"]]) {
          details.append(button(label, async () => {
            await api("admin/steward/review", {id: proposal.id, decision});
            report("Proposal review saved. No construction was started.");
            await update();
          }));
        }
      }
      queue.append(details);
    }
    notices.replaceChildren(node("h3", "Offered gifts"));
    if (!data.gifts.length) notices.append(node("p", "No gifts awaiting you.", "muted"));
    for (const gift of data.gifts) {
      notices.append(append(node("div", undefined, "actions"), node("span", gift.title),
        button("Accept gift", async () => { await api("admin/steward/claim", {id: gift.id}); await update(); })));
    }
  }

  return {root, update};
}
