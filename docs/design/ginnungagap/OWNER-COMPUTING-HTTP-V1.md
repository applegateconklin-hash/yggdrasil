# Resident Computing owner HTTP interface

Contract `YGG-046-06B-OWNER-COMPUTING-HTTP-001`, version 1 (`ResidentComputingHTTPV1`).

The owner page is served at `/resident-computing/`. It opens an application Administrator session through the existing local or paired WATCHTOWER session machinery. It introduces no credential, pairing, role or device grant. Every JSON route requires the existing authenticated Administrator session; POSTs also inherit the application's same-origin and CSRF protections. Requests do not carry installation, world, resident, environment, runtime-incarnation or owner identity. The server derives world and resident identity from the selected simulation and derives owner identity from the authenticated server-side session controller.

## Read routes

| Route | Response |
| --- | --- |
| `GET /api/admin/resident-computing/worlds` | Running Ginnungagap worlds, resident/environment/runtime IDs, active project and execution-enabled state. |
| `GET /api/admin/resident-computing/projects?world={world_id}` | Up to 64 resident project names and IDs. |
| `GET /api/admin/resident-computing/project?world={world_id}&project={project_id}` | Source-linked project facts, file metadata, objectives, execution history and revisions. |
| `GET /api/admin/resident-computing/source?world=…&project=…&path=…&start=1&end=40` | One source excerpt of at most 100 lines and 4,096 UTF-8 bytes. Reading source does not change the resident's active file or current project. |

Only currently running Ginnungagap computers are listed. The route does not start or wake a world. Midgard and stopped worlds return no computer session.

## Explicit publish and play

`POST /api/admin/resident-computing/action` takes exactly `world`, `operation` and `arguments`. Supported operations are `publish`, `games`, `start`, `run`, `input`, `output`, `status`, `save`, `resume` and `end`. A published game is one immutable resident project revision selected by the owner. `start` rejects an unpublished revision and also rejects execution unless both the application laboratory switch and that world's explicit disposable computing configuration are enabled.

Owner sessions are bound to the Administrator controller that created them. Another owner session cannot inspect, input, save, resume or end that player session. Owner environments have separate project databases, execution sessions, file trees and host admission attribution. Player output includes stdout and prompts only; source, resident-private project details, stderr and tracebacks are not player output. Game-authored owner saves are stored only in the owner environment. They do not overwrite resident source, revision history or resident save files.

## Codex A integration seam

The separate page/API is the presentation seam for 06B. The unified application shell can add a link to `/resident-computing/` when its owner-navigation contract is ready. The page has its own files and does not modify `index.html`, `app.js`, WATCHTOWER or Android presentation. A navigation link is optional for direct qualification and must not broaden the existing Administrator authorization.

## Verification

`tests/test_resident_computing_http.py` exercises Administrator authorization, project listing, bounded source inspection, explicit publication, owner gameplay in genuine WASI, separate environment/save state and cross-owner session refusal. `tests/test_world_workers.py` exercises owner gameplay over the private process-worker pipe alongside concurrent Void/Frontier sessions and shared host admission. Those fixtures use synthetic residents, mock inference and disposable roots; they do not qualify real model behavior or production containment.
