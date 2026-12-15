// The private device entry point. All credentials are carried by secure cookies.
export function createWatchtowerDialog(report) {
  const dialog = document.getElementById("pairing");
  const form = document.getElementById("pair-form");
  const summary = document.getElementById("pair-status");
  const connection = document.getElementById("connection");
  const indicator = document.getElementById("light");
  let busy = false;

  async function raw(path, body) {
    const options = body === undefined ? {} :
      {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
    const response = await fetch("/api/" + path, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error ?? "Could not reach the private connection.");
    return data;
  }

  dialog.addEventListener("cancel", event => event.preventDefault());
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    const submit = form.querySelector("button");
    submit.disabled = true;
    try {
      const result = await raw("pair", Object.fromEntries(new FormData(form)));
      form.reset();
      form.hidden = true;
      summary.textContent = "Confirm " + result.confirmation + " in WATCHTOWER devices on the Windows host.";
    } catch (error) {
      summary.textContent = error.message;
    } finally { busy = false; submit.disabled = false; }
  });

  function show(status) {
    connection.textContent = "Private device pairing";
    indicator.className = "offline";
    if (!dialog.open) dialog.showModal();
    if (busy) return;
    form.hidden = Boolean(status.pending);
    summary.textContent = status.pending
      ? "Confirm " + status.confirmation + " in WATCHTOWER devices on the Windows host."
      : "Create a code in Administrator → WATCHTOWER devices on the Windows host.";
  }

  return {
    async query() {
      let status = await raw("client");
      if (status.transport === "local") return status;
      if (!status.paired) {
        show(status);
        if (status.approved) {
          try { status = await raw("pair/activate", {}); }
          catch (error) { report(error.message); }
        }
      }
      if (status.paired && dialog.open) dialog.close();
      return status;
    },
  };
}
