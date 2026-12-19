// Live chat shares a durable transcript with the backend. Drafts remain in this tab.
function localDateTime(value) {
  return value ? new Date(value).toLocaleString(undefined,{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}) + " · " +
    (Intl.DateTimeFormat().resolvedOptions().timeZone || "local time") : "";
}
export function createConversation({node, append, button, api, refresh, onFarewell, report}) {
  const root = node("section", undefined, "talk");
  root.setAttribute("aria-label", "Live conversation");
  const header = node("div", undefined, "talk-header");
  const location = node("h3");
  const info = node("p", undefined, "muted talk-info");
  const expand = button("Expand conversation", toggle);
  expand.setAttribute("aria-expanded", "false");
  const enter = button("Enter as Matthew", async () => { await api("visitor/enter", {}); await refresh(); }, "primary");
  const leave = button("I have to go", () => depart());
  const noteToggle = button("Add farewell note", () => {
    noteForm.hidden = !noteForm.hidden;
    noteToggle.setAttribute("aria-expanded", String(!noteForm.hidden));
    if (!noteForm.hidden) noteInput.focus();
  }, "subtle");
  noteToggle.setAttribute("aria-expanded", "false");
  const noteForm = node("form", undefined, "fields farewell-note");
  noteForm.hidden = true;
  const noteInput = node("input");
  noteInput.type = "text";
  noteInput.maxLength = 180;
  const noteSend = node("button", "Send note and leave");
  noteSend.type = "submit";
  noteForm.append(append(node("label", "Optional farewell note"), noteInput), noteSend);
  noteForm.addEventListener("submit", event => {
    event.preventDefault();
    void depart(noteInput.value);
  });
  header.append(location, append(node("div", undefined, "actions"), expand, enter, leave, noteToggle));

  const history = node("div", undefined, "talk-history");
  const transcript = node("div", undefined, "transcript");
  transcript.setAttribute("aria-label", "Conversation history");
  transcript.tabIndex = 0;
  const earlier = button("Load earlier messages", loadOlder, "subtle");
  const fresh = button("New messages ↓", () => scrollToBottom(), "new-messages");
  fresh.hidden = true;
  history.append(earlier, transcript, fresh);

  const form = node("form", undefined, "fields talk-composer");
  const input = node("textarea");
  input.id = "message";
  input.maxLength = 600;
  input.rows = 2;
  const submit = node("button", "Send", "primary");
  submit.type = "submit";
  const delivery = node("p", undefined, "muted delivery");
  delivery.setAttribute("role", "status");
  form.append(append(node("label", "Message"), input), append(node("div", undefined, "talk-submit"), submit, delivery));
  root.append(header, info, noteForm, history, form);

  let activeVisit, allowed = false, sending = false, leaving = false;
  let pending, pendingDeparture, earlierCursor, lastId = 0, loadedVisit, lastSignal = 0;
  let composing = false, requestedOlder = false, rows = new Map(), formatted = new Map();

  function offerControls() {
    submit.disabled = !allowed || sending || !input.value.trim();
    input.disabled = !allowed;
    leave.disabled = leaving;
    noteSend.disabled = leaving;
  }

  function signal(active) {
    const now = performance.now();
    if (!activeVisit || (active && (!allowed || now - lastSignal < 1400))) return;
    lastSignal = active ? now : 0;
    void api("visitor/typing", {visit: activeVisit, active}).catch(() => {});
  }

  input.addEventListener("input", () => {
    grow();
    offerControls();
    signal(Boolean(input.value.trim()));
  });
  input.addEventListener("blur", () => signal(false));
  input.addEventListener("compositionstart", () => { composing = true; });
  input.addEventListener("compositionend", () => { composing = false; });
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.shiftKey || composing || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!event.repeat && !submit.disabled) form.requestSubmit();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!allowed || sending || !input.value.trim()) return;
    const body = input.value;
    if (!pending || pending.body !== body || pending.visit !== activeVisit) {
      pending = {body, visit: activeVisit, request_id: crypto.randomUUID()};
    }
    sending = true;
    delivery.textContent = "Sending…";
    offerControls();
    try {
      await api("visitor/say", pending);
      if (input.value === body) input.value = "";
      pending = undefined;
      grow();
      delivery.textContent = "Delivered";
      await refresh();
    } catch {
      delivery.textContent = "Delivery not confirmed. Retry to check or send again.";
    } finally {
      sending = false;
      offerControls();
    }
  });

  transcript.addEventListener("scroll", () => {
    if (nearBottom()) fresh.hidden = true;
  });

  function grow() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  }

  function toggle() {
    const expanded = root.classList.toggle("talk-expanded");
    expand.textContent = expanded ? "Collapse conversation" : "Expand conversation";
    expand.setAttribute("aria-expanded", String(expanded));
    grow();
  }

  async function depart(note) {
    if ((!activeVisit && !pendingDeparture) || leaving) return;
    leaving = true;
    offerControls();
    if (!pendingDeparture) {
      pendingDeparture = {visit: activeVisit};
      if (note?.trim()) pendingDeparture.note = note;
    }
    try {
      await api("visitor/farewell", pendingDeparture);
      pendingDeparture = undefined;
      noteInput.value = "";
      noteForm.hidden = true;
      noteToggle.setAttribute("aria-expanded", "false");
      await onFarewell();
    } catch (error) {
      report(error.message);
    } finally {
      leaving = false;
      offerControls();
    }
  }

  function nearBottom() {
    return transcript.scrollHeight - transcript.clientHeight - transcript.scrollTop < 38;
  }

  function scrollToBottom() {
    transcript.scrollTop = transcript.scrollHeight;
    fresh.hidden = true;
  }

  function reconcile(rowsToShow, inhabitant) {
    for (const message of rowsToShow) {
      const signature = JSON.stringify([message, inhabitant]);
      if (formatted.get(message.id) === signature) continue;
      let bubble = rows.get(message.id);
      if (!bubble) {
        bubble = node("article", undefined, "bubble " + message.speaker);
        rows.set(message.id, bubble);
      }
      formatted.set(message.id, signature);
      const name = message.speaker === "visitor" ? "Matthew" : inhabitant;
      const time = node("time", localDateTime(message.utc));
      if (message.utc) time.dateTime = message.utc;
      const meta = append(node("div", undefined, "bubble-meta"), node("b", name), time);
      if (message.pending) meta.append(node("small", "Awaiting reply", "muted"));
      bubble.replaceChildren(meta, node("p", message.body));
      if (!bubble.isConnected || !transcript.contains(bubble)) {
        const after = [...transcript.children].find(element => Number(element.dataset.message) > message.id);
        bubble.dataset.message = message.id;
        transcript.insertBefore(bubble, after ?? null);
      }
    }
  }

  let resident = "Inhabitant";
  async function loadOlder() {
    if (earlierCursor === null || earlierCursor === undefined || requestedOlder) return;
    requestedOlder = true;
    const previousHeight = transcript.scrollHeight;
    const previousTop = transcript.scrollTop;
    try {
      const page = await api("conversation?before=" + earlierCursor);
      earlierCursor = page.before;
      reconcile(page.items, resident);
      transcript.scrollTop = previousTop + transcript.scrollHeight - previousHeight;
      earlier.hidden = !earlierCursor;
    } finally { requestedOlder = false; }
  }

  return {
    root,
    reset() {
      rows.clear(); formatted.clear(); transcript.replaceChildren();
      input.value = noteInput.value = delivery.textContent = "";
      pending = pendingDeparture = activeVisit = undefined;
      lastId = 0;
    },
    update(data, place) {
      const {visitor, messages, identity, status, can_talk, controls_visit, visit, message_before} = data;
      location.textContent = visitor.active ? place : "Visit Birch Crossing";
      info.textContent = !visitor.active ? "Enter at the South Gate and approach the inhabitant to speak."
        : !controls_visit ? "Another session is controlling the visitor."
        : can_talk ? (status.paused ? "Nearby. The inhabitant is paused." : "You are within speaking distance.")
        : "Use the arrow keys, WASD or the movement pad to approach the inhabitant.";
      allowed = Boolean(can_talk && controls_visit);
      activeVisit = controls_visit ? visit : null;
      enter.hidden = visitor.active;
      leave.hidden = !controls_visit && !pendingDeparture;
      noteToggle.hidden = !controls_visit;
      if (!controls_visit) noteForm.hidden = true;
      form.hidden = !controls_visit;
      if (loadedVisit !== visit || !rows.size) earlierCursor = message_before;
      loadedVisit = visit;
      earlier.hidden = !earlierCursor;
      offerControls();
      resident = identity?.name ?? "Inhabitant";
      const atBottom = nearBottom();
      const newId = messages.at(-1)?.id ?? 0;
      reconcile(messages, resident);
      if (!lastId || atBottom) scrollToBottom();
      else if (lastId < newId) fresh.hidden = false;
      lastId = Math.max(lastId, newId);
      grow();
    },
  };
}
