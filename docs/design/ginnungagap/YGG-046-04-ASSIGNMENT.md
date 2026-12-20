PROJECT: YGGDRASIL
ASSIGNMENT: YGG-046-04
TITLE: REMOTE ADMINISTRATION, RESOURCE GOVERNANCE,
TEST LAB AND WATCHTOWER RELEASE CANDIDATE

MODEL NUMBER: GPT-6
MODEL NAME: Sol
REASONING LEVEL: High
MODE: IMPLEMENTATION AND QUALIFICATION

OWNER: Matthew
COORDINATOR: RIGR

Assignment 046-03 receives coordinator acceptance for
its isolated CPU/mock engineering scope.

The three-world concurrent execution demonstration,
600 accepted synthetic decisions, process isolation,
targeted lifecycle operations, scheduler fairness,
crash recovery and browser qualification are accepted
within their demonstrated boundaries.

Production and real-model qualification remain pending.

Proceed with implementation of Assignment 046-04.

============================================================
1. EXACT SOURCE BASELINE
============================================================

Parent:

a179d20f278f69a63c94c9e795197727c1baf883

Branch:

codex/ygg-046-03-concurrent-worlds

Verify exact remote ancestry and create:

codex/ygg-046-04-watchtower-remote-administration

Preserve all accepted 046-01, 046-02 and 046-03
functionality and regression coverage.

Preserve historical qualification evidence.

============================================================
2. PRIMARY OBJECTIVE
============================================================

Deliver a practical WATCHTOWER administration candidate
that Matthew can eventually operate from his Android
phone while away from home.

Complete the outstanding resource-admission requirements,
remote experiment management, activity summaries,
notification groundwork and release preparation.

Produce working software and qualification evidence.

Do not stop at another architectural proposal.

============================================================
3. GLOBAL RESOURCE GOVERNANCE
============================================================

Address the explicit limitations recorded in the
046-03 qualification report and design contract.

Implement host-level resource admission for the
YGGDRASIL installation.

Support:

- Configurable maximum running worlds.
- Configurable aggregate world-worker memory budget.
- Available system RAM checks.
- Configurable per-world resource priority.
- Global inference concurrency limits.
- Bounded inference queue.
- Permanent-world priority.
- Experimental-world priority.
- Test Lab priority.
- Resource reservation ownership.
- Resource-pressure diagnostics.
- Admission refusal reasons.
- Recovery after worker exit.
- Recovery after management restart.

Permanent-world priority should derive from authoritative
world classification unless explicitly overridden.

Prevent priority starvation through bounded fair scheduling.

Do not silently terminate or pause permanent residents
to accommodate experiments.

Define clear behavior when available resources cannot
support another world.

Expose requested limits, effective limits and current
resource consumption.

Provide conservative configurable defaults appropriate
to the existing workstation.

Host reference:

Windows 11 Home
Intel Core i7-14700K
128 GB RAM
RTX 4090 24 GB

Distinguish enforceable hard limits, monitored thresholds
and estimated consumption.

Do not claim control over unrelated applications or other
Ollama clients where no such control exists.

Integrate existing BROKKR resource governance and provide
a safe refusal or queue when exclusive resources cannot
be established.

============================================================
4. WATCHTOWER MOBILE ADMINISTRATION
============================================================

Complete supported mobile workflows for:

- View all registered worlds.
- View concurrently operating worlds.
- Create a disposable world.
- Select world type.
- Configure initial settings.
- Start a selected world.
- Pause and resume independently.
- Stop and restart independently.
- Inspect an individual resident.
- Inspect current and historical activities.
- View reading progress.
- View journal entries.
- View resident creations.
- Send and receive correspondence.
- Inspect pending resident requests.
- Inspect world-specific errors.
- Inspect global host health.
- Inspect inference queue state.
- Inspect resource pressure.

Support configurable world settings where technically
available.

Clearly identify which settings require:

- Immediate application.
- Next decision.
- Pause.
- Restart.
- Model reload.
- New world creation.

Show requested and effective settings separately.

Do not display misleading or nonfunctional controls.

Permanent-world destructive operations must retain
explicit authenticated confirmation and preservation
requirements.

============================================================
5. COMPLETE WHILE YOU WERE AWAY
============================================================

Extend the existing deterministic digest implementation
into a unified cross-world activity experience.

Support:

- Since last explicit review.
- Last hour.
- Last four hours.
- Overnight.
- Last 24 hours.
- Custom time range where practical.
- Individual world.
- Individual resident.
- All authorized worlds.

Include factual event-derived milestones:

- Books completed.
- New books started.
- Distinct new passages.
- Repeated passages.
- New locations visited.
- Objects created.
- Projects started or resumed.
- Journal activity.
- Correspondence.
- Resident requests.
- Significant execution failures.
- Long waiting periods.
- Operational stalls.
- Experiment completions.

Aggregate repeated reading activity into meaningful
summary entries.

Preserve access to original source events.

Maintain owner-specific durable review cursors with
correct world and lineage attribution.

Do not advance review cursors merely because a background
poll or notification occurred.

Do not introduce additional inference requests for routine
summaries.

============================================================
6. REMOTE TEST LAB
============================================================

Integrate supported Test Lab management into WATCHTOWER.

Matthew should be able to perform ordinary experiment
management from his phone.

Implement authorized workflows for:

- View experiment history.
- Review existing experiment configuration.
- Create experiment configuration.
- Save reusable experiment presets.
- Select fresh synthetic fixtures.
- Select supported world types.
- Configure independent arms.
- Configure decision targets.
- Configure MIMIR settings.
- Configure journal allowance.
- Configure correspondence policy.
- Configure inference profiles.
- Select accelerated or normal timing.
- Run readiness diagnostics.
- Review refusal reasons.
- Start authorized disposable experiments.
- Pause.
- Resume.
- Cancel.
- Inspect progress.
- Compare results.
- Download available evidence.
- Delete eligible disposable experiments.

Preserve the existing qualified decision limits.

Preserve experiment lineage and dependency protections.

Preserve existing single-use GPU clearance requirements.

Do not grant GPU authorization to ordinary paired
observers.

Remote experiment submission must participate in shared
resource admission.

Demonstrate these workflows through synthetic disposable
experiments using mock inference only.

No real GPU or model execution is authorized.

============================================================
7. NOTIFICATIONS
============================================================

Implement the independently achievable notification
capabilities of the approved WATCHTOWER architecture.

Support configurable notification categories:

- New resident message.
- Resident requests assistance.
- New creation.
- Significant project milestone.
- Book completion.
- Experiment complete.
- Experiment failed.
- World unexpectedly stopped.
- Resident runtime stalled.
- Resource admission refused.
- Owner intervention required.

Support:

- Per-world subscriptions.
- Per-resident subscriptions.
- Quiet hours.
- Priority.
- Notification aggregation.
- Deduplication.
- Persistent unread state.
- Configurable content privacy.
- Delivery status.

Implement an internal notification center.

Investigate and implement Android background delivery
through an appropriate supported transport where feasible
within the existing architecture and permissions.

Do not introduce paid cloud dependencies or external
hosting without owner approval.

Do not make unverified claims about Android delivery
while the phone application is closed.

If native background delivery requires additional
infrastructure or device approval, complete the internal
notification system and document that specific remaining
dependency.

============================================================
8. ANDROID RELEASE CANDIDATE
============================================================

Prepare a usable WATCHTOWER Android release candidate.

Target Matthew's Galaxy S24 Ultra.

Preserve the existing application package:

com.brokkr.watchtower

Preserve existing signing identity and update compatibility.

Inspect the existing authorized Android SDK, JDK and
build environment.

Do not assume the toolchain is unavailable solely because
the current shell does not expose javac or adb on PATH.

Use previously documented project-local toolchain paths
and existing build scripts where available.

Run Android compilation, navigation and security checks.

Produce a properly signed release candidate if the existing
authorized signing workflow is available and its use is
permitted.

Do not replace or regenerate existing signing identity.

Do not expose private signing material.

If signing requires separate authorization or unavailable
credentials, preserve the unsigned candidate and identify
the exact remaining release step.

Provide:

- APK filename.
- Version name.
- Version code.
- Package identity.
- SHA-256.
- Signing status.
- Upgrade compatibility status.
- Exact local artifact location.
- Physical-device acceptance checklist.

Do not install the APK on Matthew's phone automatically.

============================================================
9. REMOTE CONNECTIVITY
============================================================

Preserve the existing approved private transport architecture.

Review existing Tailscale/private HTTPS routing requirements
and WATCHTOWER management service mounting.

Implement application-side compatibility necessary for
secure remote administration.

Provide a readiness report identifying:

- Required service endpoints.
- Expected routes.
- Authentication state.
- Pairing requirements.
- Certificate requirements.
- Existing deployment assumptions.
- Remaining host configuration.
- Remaining phone configuration.

Do not expose public administrative ports.
Do not alter existing network configuration.
Do not modify existing device grants.
Do not activate production routing.

============================================================
10. PARALLEL DEVELOPMENT
============================================================

Codex B independently owns resident computing development.

Preserve its namespace:

resident_compute/
tests/resident_compute/
docs/resident-compute/
tools/resident_compute/
evidence/046-05*/

Do not merge its implementation during this assignment.

Publish stable management, authorization, resource and
world lifecycle contracts for subsequent integration.

Design resource admission to accommodate future sandbox
workers without requiring their implementation now.

============================================================
11. MANDATORY QUALIFICATION
============================================================

Use synthetic data and disposable isolated environments.

Verify at minimum:

- Three independent world workers.
- Global world-count admission.
- Aggregate resource refusal.
- Recovery of released resource reservations.
- Automatic permanent-world priority.
- Fair scheduling under saturation.
- Independent lifecycle operations.
- Unaffected world progression during another restart.
- Unified mobile observation.
- Cross-world activity digest.
- Correct acknowledgment cursors.
- Correspondence isolation.
- Mobile mock experiment creation.
- Experiment readiness.
- Experiment completion.
- Experiment cancellation.
- Evidence export.
- Eligible experiment deletion.
- Notification preferences and deduplication.
- Authentication enforcement.
- Reconnection and replay safety.
- Management restart recovery.
- Preservation of all existing World Manager,
  Midgard and Test Lab functionality.

Perform complete CPU regression.

Perform actual browser qualification at mobile viewport
sizes.

Perform applicable Android compilation and navigation
qualification.

Retain failed qualification evidence and correct
reproducible in-scope defects.

Do not weaken existing assertions to obtain a pass.

============================================================
12. ENGINEERING AND PUBLICATION
============================================================

Preserve this complete assignment in repository
documentation.

Proceed autonomously through implementation, corrective
work, qualification and publication.

Intermediate commits are encouraged for recoverability.

Do not stop after establishing the branch or producing
a plan.

Continue independent work through routine failures.

Report genuine blockers with exact evidence and complete
all unaffected work.

Publish:

- Exact source parent.
- Implementation commits.
- Final remote branch and SHA.
- Verified remote readback.
- Full qualification results.
- Browser screenshots and evidence.
- Android build artifacts and status.
- Resource measurements.
- Capability matrix.
- Known limitations.
- Remaining production requirements.
- Exact recommended next assignment.

============================================================
13. PROTECTED BOUNDARIES
============================================================

Vesper and Birch Crossing remain protected.

No live resident database access.
No production deployment.
No installed service interruption.
No resident reset.
No permanent-world activation.
No GPU inference.
No real model requests.
No phone installation.
No owner authentication changes.
No host network reconfiguration.

This authorization covers isolated implementation,
qualification, release preparation and publication.

END ASSIGNMENT.