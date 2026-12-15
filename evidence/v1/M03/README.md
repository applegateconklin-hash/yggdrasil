# M03 ecological simulation

A deterministic Windows fixture generated 1,287 stable habitat instances and 46 animals. Over 1,000 environment updates with controlled daylight, dusk and rainfall inputs it recorded 4,483 animal decisions. For the most recent 120 in-memory updates, p95 was 0.189 ms and peak was 0.349 ms. This measures the ecology state machines alone. Integrated frame time, API load and hardware usage remain release checks.

Tests verified stable seed and instance placement, protected trails, physical footprints, travel to all remote sites and movement from each species. A blocked test inference provider held the cognition worker busy while ecological transitions continued. Pause, population changes, restart and SQLite integrity passed. Private staging checks upgraded original schema 1 and intermediate schemas 2 and 3. Each retained all six original legacy tables and the stable resident ID.

The first wildlife test requested rain while expecting butterfly flight. The corrected fixture measures day flight and rainy-day rest independently. Real Ollama and physical Android demonstrations remain separate.

The clean source revision was `23b77a84e6b27edf43d84067bdc7260e3a372c37`. All 36 unit tests passed. [Windows Chrome](chrome.json) observed wildlife position and state changes with every viewer closed. The [populated map](midgard-overview.png) uses a disposable world.
