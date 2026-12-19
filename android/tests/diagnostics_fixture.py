"""Open a disposable MIMIR diagnostics endpoint for an actual WATCHTOWER client."""
from argparse import ArgumentParser
from contextlib import ExitStack
import json
from pathlib import Path
import ssl
from threading import Thread
from time import sleep

from tests.support import MockProvider, until
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer, WatchtowerServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess


def listen(scope, endpoint):
    worker = Thread(target=endpoint.serve_forever, daemon=True)
    worker.start()
    scope.callback(endpoint.shutdown)


def run(root, certificate, key):
    root.mkdir(parents=True, exist_ok=False)
    with ExitStack() as scope:
        store = Store(root / "diagnostics-world.sqlite3")
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        provider = MockProvider([{"choice": "awaken", "title": "Juniper", "body": "A disposable diagnostics fixture."}])
        simulation = Simulation(store, provider, LocalArchive(), held=True)
        scope.callback(simulation.stop)
        simulation.release_hold()
        simulation.admin("decision-diagnostics", {"enabled": True})
        simulation.admin("step", {})
        rows = until(lambda: simulation.diagnostics.records(None, 1) or None, timeout=8)
        assert rows
        local = scope.enter_context(LocalServer(0, simulation))
        origin = "https://watchtower.fixture.ts.net:18444"
        access = DeviceAccess(root / "devices.sqlite3", store.world_id, origin)
        remote = scope.enter_context(WatchtowerServer(18444, simulation, access, flow=local.flow))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        remote.socket = context.wrap_socket(remote.socket, server_side=True)
        local.watchtower = access
        listen(scope, remote)
        listen(scope, local)
        (root / "ready.json").write_text(json.dumps({"operator_port": local.server_port}), encoding="utf8")
        while not (root / "exit").exists():
            sleep(.2)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("certificate", type=Path)
    parser.add_argument("key", type=Path)
    options = parser.parse_args()
    run(options.output.resolve(), options.certificate, options.key)
