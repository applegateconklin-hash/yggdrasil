PROJECT: YGGDRASIL
SUBPROJECT: GINNUNGAGAP RESIDENT COMPUTING
ASSIGNMENT: YGG-046-05B
TITLE: RESIDENT COMPUTING HARDENING AND INTERACTION BRIDGE

MODEL NUMBER: GPT-6
MODEL NAME: Sol
REASONING LEVEL: High
MODE: IMPLEMENTATION AND QUALIFICATION

OWNER: Matthew
COORDINATOR: RIGR
ENGINEERING ROLE: CODEX B

Assignment 046-05A has received scoped acceptance for
the independent computing prototype.

Genuine Python execution, interactive programs, persistent
projects, revisions and synthetic resident separation have
passed their documented qualification scope.

Production execution remains unqualified.

Proceed with Assignment 046-05B.

============================================================
1. SOURCE CONVERGENCE
============================================================

Create isolated engineering branch:

codex/ygg-046-05b-resident-computing

Use the accepted 046-02 application baseline:

639383b59543a0e009dcd7c1fe227d9757cb7358

Integrate the accepted independent computing donor:

31059e0dbaf11e751d850cbf5c1bfdf8516f5168

Verified common ancestor:

ef31ab9a4c3216583e0694d63a03763987c25d3c

Verify exact ancestry and donor contents.

Preserve the independently qualified 046-02 application
and 046-05A computing functionality.

Limit new implementation to the resident computing
subsystem, its isolated tests, documentation, tools and
assignment-specific evidence.

Codex A independently owns 046-03 concurrent worlds and
shared inference scheduling.

Do not modify Codex A's application or scheduler files.

============================================================
2. PRIMARY OBJECTIVE
============================================================

Prepare the resident computing subsystem for future
integration with an autonomous resident.

The resident must eventually be able to work on projects
over many simulation decisions, leave programs waiting for
input, return later, correct errors, save work and resume
projects after interruptions.

Preserve genuine CPython WASI execution.

============================================================
3. INTERACTIVE EXECUTION LIFECYCLE
============================================================

The current default 15-second wall execution limit and
10-second input wait limit are unsuitable for ordinary
resident and human-paced interactive applications.

Design and implement distinct time accounting for:

- Active program execution.
- Interpreter startup.
- Waiting for input.
- Waiting for resident inference.
- Waiting for owner interaction.
- Explicit program suspension.
- Overall session lifetime.

Enforce bounded CPU execution and overall resource
ownership independently of interactive waiting.

A program legitimately waiting for input should consume
negligible CPU.

Provide configurable session lifetime and idle policies.

Avoid unlimited accumulation of suspended workers.

Support orderly cleanup, cancellation and game-authored
save/resume where appropriate.

Do not represent game save files as arbitrary Python
interpreter snapshots.

Test interactive sessions with simulated delays of:

- 5 seconds.
- 15 seconds.
- 60 seconds.
- 5 minutes.
- 30 minutes.

Use controlled clocks where appropriate to avoid wasting
wall time, supplemented by bounded real waiting checks.

Verify that an active CPU-bound program remains subject
to execution limits during all supported modes.

Ensure a program cannot evade resource limits by falsely
appearing to wait for input.

============================================================
4. INTERACTIVE LATENCY INVESTIGATION
============================================================

Investigate the reported 046-05A performance outliers.

Observed input-to-exit range:

67.82 to 4099.8 milliseconds.

Observed cancellation range:

89.35 to 4031.22 milliseconds.

Instrument the actual execution lifecycle sufficiently to
identify where the delays occur.

Measure separately:

- Worker startup.
- Interpreter initialization.
- Input readiness.
- Input delivery.
- Output availability.
- Program completion.
- Process termination.
- Cleanup.
- Supervisor receipt delivery.

Determine whether delays arise from runtime behavior,
polling, synchronization, process supervision, filesystem
activity or another measured cause.

Avoid speculative fixes without reproduction.

Preserve original outlier evidence.

Publish repeatable before-and-after measurements.

Report median, p95 and maximum measurements where sample
counts support them.

Do not claim a latency improvement without sufficient
evidence.

============================================================
5. RESOURCE AND CONTAINMENT HARDENING
============================================================

Address the outstanding 046-05A limitations.

A. Windows Job Object

Establish verified worker containment before resident
program execution is permitted.

Close the worker creation-to-assignment interval.

Demonstrate that a worker cannot execute resident code
before required resource controls are established.

B. Native memory enforcement

Qualify the native worker memory enforcement mechanism
using safely bounded, disposable test processes.

Verify actual threshold enforcement under an appropriate
reduced test configuration.

Preserve host availability.

C. Storage enforcement

Address the existing periodic-scanning quota overshoot.

Investigate a stronger bounded storage mechanism.

Establish explicit maximum possible overshoot if a strict
hard quota is unavailable.

Prevent importing files beyond configured limits.

D. Runtime integrity

Verify interpreter and runtime dependency provenance.

Record source, version, integrity validation, license and
reproducible bootstrap requirements.

E. Program isolation

Retain and extend defensive tests covering host filesystem
isolation, network denial, environment isolation,
cross-resident isolation, cancellation and recovery.

Do not weaken existing sandbox controls.

Do not introduce unrestricted host Python execution.

Document remaining security limitations honestly.

An independent containment review remains a separate
production acceptance requirement.

============================================================
6. RESIDENT ACTION BRIDGE
============================================================

Develop a standalone versioned resident-facing computing
interface provisionally named:

ResidentComputeBridgeV1

This component will eventually connect the language-model
action engine to ExecutionAdapterV1.

Implement independently against synthetic authoritative
identities and mock lifecycle providers.

Support structured actions equivalent to:

- computer_open
- computer_close
- computer_status
- project_create
- project_list
- project_open
- project_close
- file_create
- file_list
- file_read
- file_edit
- file_rename
- file_delete
- revision_save
- revision_compare
- revision_restore
- program_run
- program_input
- program_output
- program_status
- program_stop
- program_save
- reference_search
- reference_read

Determine the smallest useful action surface.

Group or consolidate operations when appropriate to
avoid overwhelming the model's context.

Each action must produce a truthful, bounded receipt.

Failed actions must identify the reason and leave
recoverable state.

Support expected-revision checks and replay-safe requests.

Do not directly modify the existing YGGDRASIL simulation
action engine.

============================================================
7. COMPUTING OBSERVATION AND DISCOVERY
============================================================

Design bounded resident observations suitable for the
existing local inference profile.

Current reference profile:

4096 context tokens
640 output tokens

Support:

- Computer availability.
- Active project.
- Current file.
- Relevant source excerpt.
- Current revision.
- Program execution state.
- Pending input prompt.
- Recent program output.
- Last execution error.
- Available computing actions.
- Outstanding project work.
- Supported documentation access.

Avoid injecting entire source files into every decision.

Demonstrate incremental development of a program larger
than one model context using bounded excerpts and targeted
edits.

Use factual records.

Do not invent interests, programming goals or desired
outcomes.

============================================================
8. PROJECT CONTINUITY
============================================================

Implement a versioned project-state interface suitable
for later MIMIR integration.

Support factual records for:

- Project creation.
- Resident-authored project name.
- Resident-authored purpose.
- Source files.
- Revision history.
- Execution attempts.
- Errors.
- Successful execution.
- Saved game state.
- Abandoned projects.
- Voluntary resumption.
- Last edited file.
- Last successful revision.

Do not automatically assign an interest or intention.

Expose reproducible, source-linked project facts to a
future cognitive adapter.

Demonstrate recovery after:

- Computer closure.
- Program interruption.
- Supervisor restart.
- Resident session interruption.
- Reopening after unrelated synthetic activities.

============================================================
9. OWNER PLAYER INTERFACE
============================================================

Develop an independent owner-play interface contract for
future WATCHTOWER integration.

Support:

- List shared games.
- Select playable revision.
- Start independent player session.
- Receive legitimate program output.
- Submit player input.
- Save supported game progress.
- Resume a saved game.
- End session.

Separate player access from author and debugger access.

An owner gameplay session must not corrupt or overwrite
the resident's project or personal saved game.

Use mock authorization providers.

Do not implement WATCHTOWER routes or Android changes.

============================================================
10. MANDATORY END-TO-END DEMONSTRATION
============================================================

Use a deterministic synthetic resident entirely through
ResidentComputeBridgeV1.

The demonstration must:

1. Discover the computer.
2. Create an original software project.
3. Write a playable Python text game incrementally.
4. Execute the program.
5. Encounter a genuine error.
6. Inspect the error.
7. Correct the source using a targeted edit.
8. Execute successfully.
9. Play multiple turns.
10. Wait through simulated resident decision delays.
11. Save game progress.
12. Close the computer.
13. Restart the computing subsystem.
14. Recover the project.
15. Resume saved gameplay.
16. Modify the game rules.
17. Save a new revision.
18. Share a playable revision through the mock contract.
19. Start a separate owner player session.
20. Verify independent resident and owner game state.

Use genuine sandbox execution for interpreter operations.

Do not use real model inference.

============================================================
11. CONCURRENT COMPUTING SUPERVISION
============================================================

Develop a host-level computing resource admission contract
that can later be connected to the 046-03 scheduler.

Prevent independently created service instances from
silently exceeding the intended shared computing limits.

Support:

- Per-resident quotas.
- Per-world quotas.
- Shared host quotas.
- Program ownership.
- Fair admission.
- Bounded waiting.
- Cancellation.
- Stale-incarnation rejection.
- Recovery of abandoned resource reservations.

Use isolated temporary resources and synthetic identities.

Keep separate resident project trees and execution sessions.

============================================================
12. QUALIFICATION AND PUBLICATION
============================================================

Run all existing 046-05A qualification tests.

Add focused tests for every new acceptance requirement.

Run the integrated application CPU regression using the
accepted 046-02 baseline.

Document any tests that require a separate subsystem test
discovery command.

Preserve original qualification evidence.

Publish:

- Exact implementation branch and final commit.
- Verified parent and donor ancestry.
- Updated execution contract.
- ResidentComputeBridgeV1 specification.
- Owner player interface contract.
- Resource-limit qualification.
- Latency investigation and measurements.
- Synthetic resident programming demonstration.
- Session recovery evidence.
- Known limitations.
- Integration instructions.
- Recommended next assignment.
- Independent remote Git readback.

Preserve the complete assignment and acceptance checklist
in repository documentation.

============================================================
13. BOUNDARIES
============================================================

No real resident access.
No production database access.
No production deployment.
No GPU usage.
No real model inference.
No existing service interruption.
No phone authorization changes.
No host security configuration changes.
No system-wide dependency installation.

Preserve Vesper and Birch Crossing.

Continue autonomously through authorized implementation,
testing, correction and publication.

Do not stop after another planning document.

Do not automatically activate resident computing or begin
subsequent engineering assignments.

END ASSIGNMENT.