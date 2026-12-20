# Complete resident history export

Open the selected world, switch to **Administrator**, and choose **Export complete resident history (XLSX)**. The browser downloads one workbook. The operation reads a consistent database snapshot and leaves the world running.

The workbook begins with **Export Guide** and **Overview**. Focused sheets cover Event History, Decision Timeline, Journal Entries, Memory History, Memory Retrievals, Reading History, Archive Passages, Conversation History, Correspondence History, Project History, Crafting History, Object Interactions, Movement History, Model Performance, and Errors and Rejections. It also includes a sheet for every application table, retained Decision Diagnostics, and Long Text continuations.

Focused history sheets begin with **event_id**, **decision_id**, **utc**, **tick**, and **world_id**. Source table sheets begin with matching related fields wherever the table has an event reference. The world ID distinguishes histories from separate worlds when comparing residents. A blank related field means that source record has no direct event link.

Schema-19 worlds add **Intentions**, **Intention Revisions**, **Trigger Matches**, **Intention Retrievals**, **Intention Exposures**, **Deferrals**, **Abandonments**, **Completion Evidence**, and **Reconsideration History**. These views also carry intention IDs and the same event, decision, world and time fields. Retrieval rows describe what was eligible and included in the serialized request; they do not establish why the resident chose an action. See [Prospective memory](prospective-memory.md).

The export includes full journal text and all current application rows. Values longer than Excel's cell limit are preserved in numbered chunks on **Long Text**; the original sheet identifies the continuation. Decision Diagnostics includes all records still present in the optional MIMIR store and records waiting in its write queue. The guide reports records dropped during the current runtime.

Earlier releases did not persist the exact memory sources recalled for each decision. New decisions record `recalled_source_events` in the event details, and **Memory Retrievals** links those events to source memories. Historical memory ownership, exposure records, and any retained diagnostic context are included. Model private reasoning traces were never stored; the workbook includes available context summaries, outcomes, and token/timing metrics.

The download requires a local Administrator session. It contains private resident and correspondence records; store it accordingly. This feature does not change desktop shortcuts or activate a new installed release.
