function localDateTime(value) {
  return value ? new Date(value).toLocaleString() + " · " + (Intl.DateTimeFormat().resolvedOptions().timeZone || "local time") : "Time unavailable";
}
export function createFoundry({node, append, api, report}) {
  const root = node("section", undefined, "foundry");
  const stock = node("ul", undefined, "list");
  const history = node("ul", undefined, "list");
  const feedback = node("p", undefined, "muted");
  feedback.setAttribute("role", "status");
  const form = node("form", undefined, "fields");
  const material = node("select");
  const quantity = node("input");
  quantity.type = "number"; quantity.min = 1; quantity.step = 1; quantity.required = true;
  const note = node("textarea");
  note.rows = 2; note.maxLength = 240;
  const related = node("select");
  const available = node("p", undefined, "muted");
  const requestField = append(node("label", "Material request"), related);
  const give = node("button", "Give materials", "primary");
  give.type = "submit";
  give.disabled = true;
  stock.setAttribute("aria-label", "Available stock");
  history.setAttribute("aria-label", "Delivery history");
  material.setAttribute("aria-label", "Material");
  related.setAttribute("aria-label", "Material request");
  form.append(append(node("label", "Material"), material), available, append(node("label", "Quantity"), quantity),
    requestField, append(node("label", "Delivery note (optional)"), note), give);
  root.append(node("h3", "Foundry"), form, feedback, node("h4", "Available stock"), stock,
    node("h4", "Delivery history"), history);

  let data;
  const pendingKey = "foundry-pending-delivery";
  function option(text, value) {
    const item = node("option", text);
    item.value = value;
    return item;
  }

  function showAvailable() {
    const selected = data?.stock.find(item => item.material === material.value);
    available.textContent = selected ? "In stock · " + selected.quantity + " " + selected.unit : "";
  }
  material.addEventListener("change", showAvailable);

  function paint(next) {
    const prior = material.value, priorRequest = related.value;
    data = next;
    quantity.max = next.maximum;
    material.replaceChildren(...data.stock.map(item => option(item.name + " (" + item.unit + ")", item.material)));
    if (prior) material.value = prior;
    showAvailable();
    stock.replaceChildren(...data.stock.filter(item => item.quantity > 0).map(item => append(node("li", undefined, "item"),
      node("strong", item.name), node("small", item.quantity + " " + item.unit))));
    if (!stock.children.length) stock.append(node("li", "The shelves are empty.", "muted"));
    related.replaceChildren(option("No linked request", ""),
      ...data.requests.map(item => option((item.fulfilled ? "Previously supplied · " : "") + item.body.slice(0, 95), item.id)));
    related.value = [...related.options].some(option => option.value === priorRequest) ? priorRequest : "";
    requestField.hidden = !data.requests.length;
    const names = Object.fromEntries(data.stock.map(item => [item.material, item.name]));
    history.replaceChildren(...data.deliveries.map(item => append(node("li", undefined, "item"),
      node("strong", item.units + " · " + names[item.material]), node("small", localDateTime(item.utc)),
      ...(item.note ? [node("p", item.note)] : []))));
    if (!data.deliveries.length) history.append(node("li", "No deliveries recorded.", "muted"));
    give.disabled = false;
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!data || give.disabled) return;
    const item = data.stock.find(row => row.material === material.value);
    if (!item) return;
    const amount = Number(quantity.value);
    const payload = {world: data.world, material: material.value, quantity: amount, note: note.value.trim()};
    if (related.value) payload.request_mail = Number(related.value);
    const canonical = JSON.stringify(payload);
    let pending;
    try { pending = JSON.parse(sessionStorage.getItem(pendingKey)); } catch { pending = null; }
    if (pending?.payload !== canonical) {
      if (!confirm("Deliver " + amount + " " + item.unit + " of " + item.name + " to the Foundry?")) return;
      pending = {payload: canonical, key: crypto.randomUUID()};
      sessionStorage.setItem(pendingKey, JSON.stringify(pending));
    }
    give.disabled = true;
    try {
      const next = await api("foundry/give", {...payload, request_id: pending.key});
      sessionStorage.removeItem(pendingKey);
      paint(next);
      quantity.value = "";
      note.value = "";
      related.value = "";
      feedback.textContent = "Delivery receipt " + next.receipt.id + " · " + amount + " " + item.unit + " of " + item.name;
      report(next.receipt.duplicate ? "The existing delivery was confirmed." : "Materials delivered.");
    } catch (error) {
      feedback.textContent = error.message;
      report(error.message);
    } finally {
      give.disabled = false;
    }
  });
  return {root, renew: async () => {
    try { paint(await api("foundry")); }
    catch (error) { report(error.message); }
  }};
}
