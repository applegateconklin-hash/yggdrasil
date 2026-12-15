# Foundry — Mobile material deliveries and V2 design backlog

Status: owner-requested material delivery control; V2 design ideas only. Add the mobile material delivery requirement to YGGDRASIL-V1-FOUNDATIONS, coordinating with the owner's existing Foundry stock request. This does not authorize a new goal, production changes, network activation, or V2 implementation.

## V1 requirement: Give materials

Provide an owner-only Administrator → Foundry → Give materials action in both the Windows and Android/mobile interfaces.

- Display the selected world's actual available material inventory, quantities and units.
- Allow the owner to select a supported material and positive quantity, optionally add a short delivery note, and confirm a delivery to the Foundry's storage.
- Reuse the existing inventory and stewardship actions; do not create a separate mobile inventory or independent world.
- Validate material IDs, quantities, limits, ownership, world identity and permission on the server. Commit a delivery transactionally and deduplicate retried requests.
- Show a delivery receipt and updated stock. Keep an auditable delivery history. Never modify the inhabitant's journal, memories or existing possessions to represent a delivery.
- Make the new supplies discoverable through normal perception and inventory inspection. An explicit accompanying note may be delivered through the supported correspondence system. Do not fabricate gratitude, force a project or imply that supplies were physically purchased.
- Where material requests already exist, allow an owner to fulfill a request using this same action.
- Use a narrowly scoped authenticated mobile owner capability for giving virtual materials. This does not grant remote reset, world selection, restore, shutdown, host access, or other sensitive administration privileges.
- Keep remote connectivity disabled until separately authorized. Implement and test the mobile interface and authorization in isolation now; actual remote Android qualification remains pending until the owner enables private networking and participates in testing.

Integrate the requirement into M06 WATCHTOWER, M08 creation/stewardship and M10 final regression. Preserve current milestones and the existing owner world.

Acceptance: on disposable worlds, verify desktop and mobile delivery controls, shared stock and persistence, positive quantities, invalid input rejection, unauthorized access denial, retries without duplicate delivery, and normal local discovery. Record actual device evidence separately from browser emulation. Do not claim remote operation if it was not exercised.

## V2 — proposed Foundry and embodiment backlog

Ideas for later design approval, not instructions to expand the active V1 goal:

1. Immersive world presentation: 3D village, interiors, first/third-person visits and richer animation, preserving existing world geometry, identities and history.
2. Independent design: drafting tools, sketches, measurements, material properties, supported custom designs rather than only fixed recipes.
3. Multi-stage manufacturing: component creation, assemblies, unfinished workbench projects, experiments and revisions.
4. Expanded toolsets: woodworking, metalworking, measuring instruments and appropriate simulated manufacturing equipment.
5. Material logistics: requests, delivery history, restocking, stock organization and project-specific material planning.
6. Creative pursuits: art, furniture, decorations and functional inventions with persistent visible results.

Keep V1's existing foundational crafting and stocked Foundry scope. Do not prematurely introduce an economy, arbitrary host execution, unrestricted crafting, or another autonomous inhabitant. Review V2 scope with the owner after V1 is qualified.
