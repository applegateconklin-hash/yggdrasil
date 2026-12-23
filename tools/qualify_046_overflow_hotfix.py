"""Build a disposable installed-release 54-offer overflow fixture."""

import argparse
import ast
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import ObservationBudgetExceeded, Simulation
from yggdrasil.store import Store


INSTALLED_SOURCE = "01e8a3d3e36b5bc5807ff3e58d41a47b91e51532"


def installed_encoder():
    """Load only the encoder function from the exact installed source commit."""
    source = subprocess.check_output(["git", "show", f"{INSTALLED_SOURCE}:yggdrasil/simulation.py"],
                                     text=True)
    module = ast.parse(source)
    simulation = next(node for node in module.body if isinstance(node, ast.ClassDef)
                      and node.name == "Simulation")
    method = next(node for node in simulation.body if isinstance(node, ast.FunctionDef)
                  and node.name == "encode_observation")
    method.decorator_list = []
    namespace = {"json": json, "ObservationBudgetExceeded": ObservationBudgetExceeded}
    exec(compile(ast.Module(body=[method], type_ignores=[]), "<installed encoder>", "exec"), namespace)
    return namespace["encode_observation"]


def build(*, raw=False, name_suffix="", id_pad=0, first_id_extra=0,
          exercise_recovery=False):
    with TemporaryDirectory() as root:
        with closing(Store(Path(root) / "synthetic.sqlite3", terrain_seed=54)) as store:
            provider = MockProvider([{"choice": "awaken", "title": "Alder",
                                      "body": "Synthetic resident for overflow qualification."}])
            sim = Simulation(store, provider, LocalArchive(store),
                             clock=VirtualClock(), controlled=True)
            try:
                sim.advance_to_ready()
                sim.controlled_decision()
                state = store.state(store.db)
                base = sim.world_definition
                original = offer(state, store.db, store, sim.archive, sim.habitat, sim.presence,
                                 sim.research, sim.ecology.animals, base)
                objects = {f"fixture_{index}{'a' * id_pad}{'b' * (first_id_extra if index == 0 else 0)}":
                           {"name": f"Ordinary object {index}{name_suffix}",
                           "place": "home", "xy": [300, 250], "actions": ["inspect"],
                           "description": "A plain synthetic object."}
                           for index in range(54 - len(original))}
                definition = replace(base, objects=base.objects | objects)
                sim.world_definition = definition
                sim.actions.world_definition = definition
                choices = offer(state, store.db, store, sim.archive, sim.habitat, sim.presence,
                                sim.research, sim.ecology.animals, definition)
                if len(choices) != 54:
                    raise RuntimeError(f"Expected 54 legal offers; got {len(choices)}")
                if raw:
                    with patch.object(Simulation, "encode_observation", staticmethod(
                            lambda frame, config: json.dumps(frame, ensure_ascii=False, separators=(",", ":")))):
                        baseline = json.loads(sim.observation(store.db, state, choices))
                else:
                    baseline = json.loads(sim.observation(store.db, state, choices))
                if exercise_recovery:
                    before_identity = deepcopy(state["identity"])
                    prior_calls = len(provider.calls)
                    sim.advance_to_ready()
                    with patch.object(Simulation, "encode_observation",
                                      staticmethod(installed_encoder())):
                        try:
                            sim.controlled_decision()
                        except ObservationBudgetExceeded as installed_error:
                            prior_error = str(installed_error)
                        else:
                            raise RuntimeError("Installed decision unexpectedly prepared successfully.")
                    if len(provider.calls) != prior_calls:
                        raise RuntimeError("Installed overflow reached the model provider.")
                    sim.controlled_decision()
                    after = store.state(store.db)
                    return baseline, state["config"], {
                        "installed_error": prior_error,
                        "prior_provider_calls": prior_calls,
                        "provider_calls_after_recovery": len(provider.calls),
                        "offered_actions_after_recovery": len(provider.calls[-1]["choices"]),
                        "identity_preserved": after["identity"] == before_identity,
                        "last_action": after["activity"]["kind"],
                    }
                return baseline, state["config"]
            finally:
                sim.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    baseline, config = build(raw=True)
    encode_installed = installed_encoder()
    if not isinstance(baseline.get("activity_summary"), dict):
        raise RuntimeError("The synthetic frame is missing its activity summary.")
    for length in range(5000):
        frame = deepcopy(baseline)
        frame["activity_summary"]["synthetic_context_note"] = "x" * length
        try:
            encoded = encode_installed(deepcopy(frame), config)
            observed = len(encoded.encode("utf-8"))
        except ObservationBudgetExceeded as exc:
            match = re.search(r"Observation is (\d+) UTF-8 bytes, above the (\d+)-byte cap", str(exc))
            if not match:
                raise
            observed = int(match[1])
        if observed == 7374:
            natural, natural_config = build(raw=True, id_pad=83)
            try:
                encode_installed(deepcopy(natural), natural_config)
            except ObservationBudgetExceeded as natural_failure:
                natural_error = str(natural_failure)
            else:
                raise RuntimeError("The unpadded dense-object fixture did not overflow installed source.")
            recovered = Simulation.encode_observation(deepcopy(natural), natural_config)
            if set(json.loads(recovered)["choices"]) != set(natural["choices"]):
                raise RuntimeError("Candidate packing lost a legal choice.")
            _baseline, _config, operation = build(raw=True, id_pad=83,
                                                   exercise_recovery=True)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps({"numeric_frame": frame, "natural_frame": natural,
                                              "config": config, "offers": len(frame["choices"]),
                                              "installed_numeric_bytes": observed,
                                              "installed_natural_error": natural_error,
                                              "candidate_natural_bytes": len(recovered.encode()),
                                              "decision_recovery": operation},
                                             ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"Matched installed overflow: {observed}/7296 bytes, 54 legal offers, note length {length}; "
                  f"natural dense-object overflow {natural_error}; candidate {len(recovered.encode())} bytes.")
            return
    raise RuntimeError("Could not reproduce the reported 7,374-byte observation in this fixture range.")


if __name__ == "__main__":
    main()
