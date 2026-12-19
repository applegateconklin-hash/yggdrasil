(token => {
  if (window.top !== window || window.__watchtowerAndroid) return;
  const allowed = new Set(["yggdrasil-actions.csv", "yggdrasil-decision-diagnostics.jsonl"]);
  const blobs = new Map();
  const createURL = URL.createObjectURL.bind(URL);
  const revokeURL = URL.revokeObjectURL.bind(URL);
  URL.createObjectURL = blob => {
    const url = createURL(blob);
    if (blob instanceof Blob && ["text/csv", "application/x-ndjson"].includes(blob.type.split(";")[0])) {
      // Keep the object already received through the authorized request. The host CSP blocks blob fetches.
      if (blobs.size === 4) blobs.delete(blobs.keys().next().value);
      blobs.set(url, blob);
    }
    return url;
  };
  URL.revokeObjectURL = url => {
    blobs.delete(url);
    return revokeURL(url);
  };
  let port;
  let sharing = false;
  const report = state => port?.postMessage(JSON.stringify({state}));
  window.addEventListener("message", event => {
    // Android's WebMessage originates in the embedder, which may expose an opaque origin.
    if (event.data !== token || event.ports.length !== 1 ||
        (event.origin && event.origin !== "null" && event.origin !== location.origin)) return;
    port?.close();
    port = event.ports[0];
  });

  document.addEventListener("click", async event => {
    const link = event.target.closest?.("a[download]");
    if (!port || !link || !allowed.has(link.download) || !link.href.startsWith("blob:")) return;
    event.preventDefault();
    if (sharing) return;
    sharing = true;
    const channel = port;
    try {
      const blob = blobs.get(link.href);
      blobs.delete(link.href);
      if (!blob || blob.size < 1 || blob.size > 16 * 1024 * 1024) {
        report("This export is empty or exceeds the Android sharing limit.");
        return;
      }
      channel.postMessage(JSON.stringify({start: link.download, size: blob.size}));
      for (let offset = 0; offset < blob.size; offset += 32768) {
        const bytes = new Uint8Array(await blob.slice(offset, offset + 32768).arrayBuffer());
        channel.postMessage(JSON.stringify({chunk: btoa(String.fromCharCode(...bytes))}));
      }
      channel.postMessage('{"done":true}');
    } catch {
      report("The export could not be shared.");
    } finally {
      sharing = false;
    }
  }, true);

  let sequence = 0;
  window.__watchtowerAndroid = target => {
    const attempt = ++sequence;
    const mode = target === "talk" ? "visitor" : "observer";
    const panel = target === "talk" ? "talk" : target === "history" ? "events" : "resident";
    const deadline = Date.now() + 4500;
    let modeRequested = false;
    const find = () => {
      if (attempt !== sequence) return;
      const modeButton = document.querySelector('[data-mode="' + mode + '"]');
      const tab = document.querySelector('[data-tab="' + panel + '"]');
      if (modeButton?.getAttribute("aria-current") === "page") {
        const feed = document.querySelector('[data-feed="events"]');
        if (target === "history" && feed) {
          if (feed.disabled) { report("History requires an Observer grant with archive access."); return; }
          document.querySelector('[data-mobile-view="activity"]')?.click();
          feed.click();
          document.querySelector(".activity-feed")?.scrollIntoView({block: "start"});
          return;
        }
        if (target === "world") {
          document.querySelector('[data-mobile-view="workspace"]')?.click();
          document.querySelector('[data-inspector="resident"]')?.click();
        }
        if (tab) {
          tab.click();
          const destination = target === "world" ? document.querySelector(".page-top") : document.querySelector(".details");
          destination?.scrollIntoView({block: "start"});
          return;
        }
      }
      if (!modeRequested && modeButton && !modeButton.hidden && modeButton.getAttribute("aria-current") !== "page") {
        modeRequested = true;
        modeButton.click();
      }
      if (Date.now() < deadline) setTimeout(find, 100);
      else if (!document.querySelector("#pairing[open]")) {
        if (target === "history") report("History requires an Observer grant with archive access.");
        if (target === "talk") report("Conversation requires a Visitor grant.");
      }
    };
    find();
  };
})
