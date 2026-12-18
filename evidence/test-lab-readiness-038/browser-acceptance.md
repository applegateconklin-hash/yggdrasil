# WATCHTOWER Test Lab readiness — browser acceptance

Result: **PASS (standalone GUI and mock workflow only)**

- Started the isolated standalone service on `127.0.0.1:63090`, process 63376, with `--test-lab-only`, `YGG_TEST_LAB_MOCK=1`, and a unique temporary data root. `/api/test-lab/ready` returned `ready: true`, `mode: standalone-test-lab`.
- Opened a new hidden ChatGPT in-app browser tab. The owner's Chrome windows were not activated or changed. The page title was `YGGDRASIL · WATCHTOWER Test Lab`; the rendered page identified itself as a disposable-only service and had no world canvas.
- Used the actual form to select `mock:fixture`, mock execution, two arms, and two decisions per arm. **Check readiness** rendered one READY card after correcting a duplicate-card redraw defect. It displayed per-check states, the configured profile, a 15-second expiry, and that the preview was not authorization. The mock check did not contact Ollama or run inference.
- Started and completed mock run `93267605ad72483d8602809e9f12d42d`: Memory off 2/2, Memory on 2/2. The UI displayed the comparison table, action log, history and exports. This is GUI workflow evidence, not autonomous behavioral or model qualification.
- Clicked the UI's JSON results export; the browser saved `results.json`. The run record and browser download are retained under this evidence directory. The screenshots were captured in the browser tool output during this qualification session; they are not stored as image files.
- Stopped the service using the UI's **Stop Test Lab backend** control. PID 63376 exited and a follow-up HTTP request to port 63090 failed to connect.

The temporary backend used no resident-world database and performed no model or GPU inference. The mock reports are marked as functional fixtures by the application.
