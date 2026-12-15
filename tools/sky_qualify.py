"""Verify a public weather sample and Shared Sky rendering in disposable Chrome."""

from argparse import ArgumentParser
from contextlib import ExitStack
import json
from pathlib import Path
from threading import Thread
from time import monotonic

from playwright.sync_api import expect, sync_playwright

from tests.support import MockProvider, until
from tools.local_api import local_request
from tools.smoke import command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.sky import SkySettings
from yggdrasil.store import Store


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    began = monotonic()
    source_commit = command(["git", "rev-parse", "HEAD"])
    dirty = bool(command(["git", "status", "--porcelain"]))
    store = Store(args.output / "sky-world.sqlite3")
    with store.transaction() as db:
        world = store.state(db)
        world["config"].update(paused=True, retries=0)
        store.save(db, world)
    settings = SkySettings(47.38, 8.54, "Europe/Zurich")
    with ExitStack() as scope:
        simulation = Simulation(store, MockProvider(), LocalArchive(), sky_settings=settings)
        scope.callback(simulation.stop)
        server = scope.enter_context(LocalServer(0, simulation))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        scope.callback(worker.join, 3)
        scope.callback(server.shutdown)
        playwright = scope.enter_context(sync_playwright())
        browser = playwright.chromium.launch(channel="chrome")
        scope.callback(browser.close)
        page = browser.new_page(viewport={"width": 1440, "height": 990})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(server.origin)
        expect(page.locator("#connection")).to_have_text("Local world online")
        page.get_by_role("button", name="Administrator").click()
        page.get_by_label("Weather mode").select_option("shared")
        page.get_by_role("button", name="Apply sky settings").click()
        last = until(lambda: (sample if (sample := simulation.snapshot()["sky"])["status"] == "current" else False),
                     timeout=15)
        assert last["sample"] and last["retrieved"] and last["forecast"]
        assert last["source"] == "Open-Meteo weather model"
        page.get_by_role("button", name="Observer").click()
        page.get_by_role("button", name="Sky", exact=True).click()
        expect(page.get_by_role("heading", name="Next hours")).to_be_visible()
        expect(page.get_by_text("Open-Meteo weather model · current")).to_be_visible()
        page.screenshot(path=args.output / "shared-sky-public-fixture.png", full_page=True)
        page.get_by_role("button", name="Administrator").click()
        page.get_by_label("Weather mode").select_option("manual")
        page.get_by_label("Rain mm").fill("2")
        page.get_by_label("Snow cm").fill("0")
        page.get_by_label("Cloud cover %").fill("95")
        page.get_by_role("button", name="Apply sky settings").click()
        expect(page.locator("#sky-state")).to_have_text("Rain · manual")
        page.get_by_role("button", name="Observer").click()
        page.get_by_role("button", name="Sky", exact=True).click()
        page.get_by_role("button", name="Enable sound").click()
        expect(page.get_by_role("button", name="Mute sound")).to_have_attribute("aria-pressed", "true")
        page.get_by_role("button", name="Mute sound").click()
        expect(page.get_by_role("button", name="Enable sound")).to_have_attribute("aria-pressed", "false")
        page.screenshot(path=args.output / "manual-rain.png", full_page=True)
        assert not errors, errors
    results = {"source_commit": source_commit, "working_tree_dirty_at_start": dirty, "elapsed_seconds": round(monotonic() - began, 2),
               "reference": "Zurich public fixture", "source": last["source"], "status": last["status"],
               "sample_utc": last["sample"], "retrieved_utc": last["retrieved"], "forecast_points": len(last["forecast"]),
               "civil": last["civil"], "sun_source": last["sun_source"], "conditions": last["conditions"],
               "manual_rain_visible": True, "audio_controls_operational": True, "page_errors": errors}
    report = json.dumps(results, indent=2)
    (args.output / "summary.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
