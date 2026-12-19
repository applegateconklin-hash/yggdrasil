"""Disposable-world autonomous driver with a virtual monotonic clock.

This is an importable qualification component, not a production launcher. The
caller owns the isolated database, inference provider, and resource guard.
"""

import json
import time

from yggdrasil.research import OUTBOUND


class VirtualClock:
    def __init__(self, start=0.0):
        self.value = float(start)

    def __call__(self):
        return self.value

    def advance_to(self, target):
        if target < self.value:
            raise ValueError("Virtual time cannot move backward.")
        self.value = float(target)


def run_until_actions(simulation, *, target=50, wall_limit=3600, simulated_limit=7200,
                      max_cycles=None, on_action=None, before_cycle=None, allow_small=False,
                      lab_target=False):
    """Run serialized autonomous cycles and retain each committed action.

    The caller supplies a controlled Simulation and must independently enforce
    any live GPU window. Inference takes real wall time; activity and ecology
    advance on the virtual clock through the ordinary simulation methods.
    """
    allowed = ((type(target) is int and 1 <= target <= 1000) if lab_target else
               (type(target) is int and 1 <= target <= 200) if allow_small else
               target in (50, 100, 200))
    if not simulation.controlled or not allowed or wall_limit <= 0 or simulated_limit <= 0:
        raise ValueError("Use a controlled disposable simulation and a 50, 100 or 200 action target.")
    start_wall = time.monotonic()
    start_tick = simulation.tick()
    max_cycles = max_cycles or target * 3
    actions = []
    cycles = 0
    with simulation.store.lock:
        last_event = simulation.store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    while len(actions) < target:
        if before_cycle is not None:
            before_cycle(simulation)
        if cycles >= max_cycles:
            raise RuntimeError(f"Stopped after {cycles} cycles with only {len(actions)} accepted actions.")
        if time.monotonic() - start_wall >= wall_limit:
            raise TimeoutError(f"Wall-time cutoff after {len(actions)} accepted actions.")
        simulation.advance_to_ready()
        if simulation.tick() - start_tick > simulated_limit:
            raise TimeoutError(f"Simulated-time cutoff after {len(actions)} accepted actions.")
        simulation.controlled_decision()
        cycles += 1
        if time.monotonic() - start_wall > wall_limit:
            raise TimeoutError(f"Wall-time cutoff after {len(actions)} accepted actions.")
        with simulation.store.lock:
            rows = simulation.store.db.execute(
                "SELECT id,utc,tick,kind,summary,details FROM events "
                "WHERE id>? AND origin='inhabitant' ORDER BY id", (last_event,)).fetchall()
            last_event = simulation.store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        if len(rows) > 1:
            raise RuntimeError("A controlled cycle committed multiple resident actions.")
        if rows:
            row = rows[0]
            action = {"event_id": row["id"], "utc": row["utc"], "tick": row["tick"], "kind": row["kind"],
                      "summary": row["summary"], "details": json.loads(row["details"])}
            actions.append(action)
            if on_action:
                on_action(action)
            if action["kind"] in OUTBOUND:
                raise RuntimeError("Asynchronous Internet Archive actions require a separate receipt driver.")
        if simulation.tick() - start_tick > simulated_limit:
            raise TimeoutError(f"Simulated-time cutoff after {len(actions)} accepted actions.")
    # Finish the final activity, including a pending movement arrival, while
    # preserving the target as the final accepted decision count.
    with simulation.store.lock:
        state = simulation.world(simulation.store.db)
    remaining = max(0, state["activity"]["until"] - state["tick"])
    if remaining:
        simulation.controlled_activity_seconds += remaining
        simulation.advance_controlled(simulation.clock() + remaining + .001)
    if simulation.tick() - start_tick > simulated_limit:
        raise TimeoutError(f"Simulated-time cutoff after {len(actions)} accepted actions.")
    return {"accepted": len(actions), "cycles": cycles, "actions": actions,
            "wall_seconds": time.monotonic() - start_wall,
            "simulated_seconds": simulation.tick() - start_tick,
            "inference_seconds": simulation.controlled_inference_seconds,
            "activity_wait_seconds": simulation.controlled_activity_seconds,
            "scheduler_wait_seconds": simulation.controlled_scheduler_wait_seconds}
