// Correspondence is asynchronous and does not create a visitor.
function localDateTime(value) {
  return value ? new Date(value).toLocaleString() + " · " + (Intl.DateTimeFormat().resolvedOptions().timeZone || "local time") : "Time unavailable";
}
export function createMail({node, append, button, api, report, openReading}) {
  const root = node("section", undefined, "mail-panel");
  const inbox = node("div", undefined, "mail-inbox");
  const subtitle = node("p", undefined, "muted");
  const composer = node("form", undefined, "fields");
  const replyLabel = node("p", undefined, "muted");
  const body = node("textarea");
  body.rows = 5;
  body.maxLength = 1800;
  body.required = true;
  const kind = node("select");
  for (const name of ["note", "question", "request", "suggestion", "invitation"]) {
    const option = node("option", name[0].toUpperCase() + name.slice(1));
    option.value = name;
    kind.append(option);
  }
  const send = node("button", "Send letter", "primary");
  send.type = "submit";
  const delivery = node("p", undefined, "muted");
  delivery.setAttribute("role", "status");
  composer.append(replyLabel, append(node("label", "Category"), kind), append(node("label", "Letter"), body),
    append(node("div", undefined, "actions"), send, button("Clear reply target", () => replyTo(null), "subtle")), delivery);
  const notice = node("details");
  const settings = node("form", undefined, "fields");
  const enable = node("input");
  enable.type = "checkbox";
  const start = node("input");
  const end = node("input");
  start.type = end.type = "time";
  start.required = end.required = true;
  const save = node("button", "Save notice settings");
  save.type = "submit";
  settings.append(append(node("label", "Show notices while the mailbox is open"), enable),
    append(node("label", "Quiet hours begin"), start), append(node("label", "Quiet hours end"), end), save);
  notice.append(node("summary", "Notifications and quiet hours"), settings);
  root.append(node("h3", "Correspondence"), subtitle, composer, inbox, notice);

  let reply, pending, before, settingsEdited = false, resident = "Inhabitant", generation = 0;
  const cache = new Map();

  function replyTo(item) {
    reply = item?.id;
    replyLabel.textContent = item ? `Replying to letter ${item.id} · ${item.kind}` : "New letter";
    if (item) body.focus();
  }
  replyTo(null);

  function renderInbox(unread) {
    subtitle.textContent = unread ? `${unread} unread` : "No unread letters";
    inbox.replaceChildren();
    if (!cache.size) inbox.append(node("p", "No letters yet.", "muted"));
    for (const item of [...cache.values()].sort((a, b) => b.id - a.id)) {
      const incoming = item.sender !== "rigr";
      const header = append(node("h4", incoming ? resident : "Matthew"), node("small",
        ` · ${item.kind} · ${localDateTime(item.sent)} · ${item.received ? "Read" : "Delivered"}`));
      const message = node("p", item.body, "mail-body");
      const controls = node("div", undefined, "actions");
      if (incoming && !item.received) controls.append(button("Mark read", async () => {
        await api("mail/read", {id: item.id});
        await update(resident);
      }));
      if (incoming) controls.append(button("Reply to letter", () => replyTo(item), "subtle"));
      if (item.artifact) controls.append(button("Open " + item.artifact_title, async () => {
        const artifact = await api("creations/" + encodeURIComponent(item.artifact));
        openReading(artifact.kind, artifact.title, artifact.body, "Shared with this letter");
      }, "subtle"));
      inbox.append(append(node("article", undefined, "letter"), header, message, controls));
    }
    if (before) inbox.append(button("Older letters", async () => {
      const page = await api("mail?before=" + before);
      for (const item of page.items) cache.set(item.id, item);
      before = page.before;
      renderInbox(page.unread);
    }));
  }

  function timeLabel(minutes) {
    return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
  }
  function minutes(value) {
    const [hour, minute] = value.split(":").map(Number);
    return hour * 60 + minute;
  }

  async function update(name) {
    const sequence = ++generation;
    resident = name;
    const page = await api("mail");
    if (sequence !== generation || !root.isConnected) return;
    cache.clear();
    for (const item of page.items) cache.set(item.id, item);
    before = page.before;
    renderInbox(page.unread);
    if (!settingsEdited) {
      enable.checked = Boolean(page.preferences.notices);
      start.value = timeLabel(page.preferences.quiet_start);
      end.value = timeLabel(page.preferences.quiet_end);
    }
    if (page.unread && page.preferences.notices && document.visibilityState === "visible") {
      const result = await api("mail/notice", {});
      if (result.notice && root.isConnected && document.visibilityState === "visible") {
        report(result.notice.unread === 1 ? "You have an unread letter." : `You have ${result.notice.unread} unread letters.`);
      }
    }
  }

  composer.addEventListener("submit", async event => {
    event.preventDefault();
    if (send.disabled || !body.value.trim()) return;
    const fields = {body: body.value, kind: kind.value};
    if (reply) fields.reply_to = reply;
    const signature = JSON.stringify(fields);
    if (pending?.signature !== signature) pending = {signature, request_id: crypto.randomUUID()};
    send.disabled = true;
    delivery.textContent = "Sending…";
    try {
      await api("mail/send", {...fields, request_id: pending.request_id});
      delivery.textContent = "Delivered";
      if (body.value === fields.body) body.value = "";
      replyTo(null);
      pending = undefined;
      await update(resident);
    } catch {
      delivery.textContent = "Delivery not confirmed. Retry from this draft.";
    } finally { send.disabled = false; }
  });

  settings.addEventListener("input", () => { settingsEdited = true; });
  settings.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      await api("mail/preferences", {notices: enable.checked, quiet_start: minutes(start.value), quiet_end: minutes(end.value)});
      settingsEdited = false;
      report("Notification settings saved.");
      await update(resident);
    } catch (error) { report(error.message); }
  });

  return {root, update, reset() {
    generation++; cache.clear(); inbox.replaceChildren(); body.value = ""; pending = undefined; replyTo(null);
  }};
}
