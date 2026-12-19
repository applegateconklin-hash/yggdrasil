const status = document.querySelector("#state");
const editor = document.querySelector("#editor");
let token;
async function call(path, body) {
  const response = await fetch(path, {method: body ? "POST" : "GET", cache: "no-store",
    headers: {"Content-Type": "application/json", ...(token ? {Authorization: `Bearer ${token}`} : {})},
    ...(body ? {body: JSON.stringify(body)} : {})});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Local request failed (${response.status}).`);
  return result;
}
try {
  token = (await call("/api/session", {mode: "admin"})).token;
  const world = await call("/api/world-manager");
  if (!world.empty) { location.reload(); }
  else {
    const select = document.querySelector("#profile");
    for (const item of world.profiles) {
      const option = document.createElement("option");
      option.value = item.id; option.textContent = `${item.name} · ${item.model}`;
      select.append(option);
    }
    select.value = world.profiles.find(item => item.name === "FULL COGNITIVE WORKSPACE — FRESH START")?.id || select.value;
    const content = world.content_inventory;
    document.querySelector("#inventory").textContent = `${content.library.length} books · ${content.places.length} places · ${content.objects.length} objects. The original eight Genesis books are absent.`;
    status.textContent = "Ready · no worlds registered";
    editor.hidden = false;
    document.querySelector("#create").addEventListener("click", async () => {
      const name = document.querySelector("#name").value.trim();
      const classification = document.querySelector("#classification").value;
      const profile_id = select.value;
      if (!name || !profile_id) { status.textContent = "Enter a name and choose a startup profile."; return; }
      if (!confirm(`Create ${classification.toUpperCase()} world “${name}” from the selected profile?`)) return;
      const button = document.querySelector("#create"); button.disabled = true;
      status.textContent = "Creating the world…";
      try {
        await call("/api/admin/world-manager/create", {world: null, revision: null,
          confirm: true, name, classification, profile_id, terrain: "new",
          welcome_letter: document.querySelector("#letter").checked});
        location.reload();
      } catch (error) { status.textContent = error.message; button.disabled = false; }
    });
  }
} catch (error) { status.textContent = error.message; }
