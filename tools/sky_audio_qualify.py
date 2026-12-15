"""Verify Shared Sky rendering and browser audio without sending audio to speakers."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from threading import Thread
from time import monotonic

from playwright.sync_api import expect, sync_playwright

from tests.support import MockProvider, until
from tools.smoke import command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world import PLACES, resident_position


AUDIO_PROBE = """
const connectNormally = AudioNode.prototype.connect;
const makeOscillator = BaseAudioContext.prototype.createOscillator;
window.scheduledSkyTones = [];
BaseAudioContext.prototype.createOscillator = function() {
  const oscillator = makeOscillator.call(this);
  const begin = oscillator.start.bind(oscillator);
  oscillator.start = (...args) => {
    window.scheduledSkyTones.push(oscillator.type);
    return begin(...args);
  };
  return oscillator;
};
AudioNode.prototype.connect = function(destination, ...ports) {
  if (destination !== this.context.destination || window.skyProbe) {
    return connectNormally.call(this, destination, ...ports);
  }
  const probe = this.context.createAnalyser();
  const silent = this.context.createGain();
  silent.gain.value = 0;
  connectNormally.call(this, probe, ...ports);
  connectNormally.call(probe, silent);
  connectNormally.call(silent, destination);
  window.skyProbe = probe;
  return destination;
};
"""

MEASURE = """
async () => {
  const analyser = window.skyProbe;
  if (!analyser) throw Error("The application's audio output is unavailable.");
  const values = new Float32Array(analyser.fftSize);
  let power = 0;
  for (let pass = 0; pass < 18; pass++) {
    analyser.getFloatTimeDomainData(values);
    for (const point of values) power += point * point;
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  return Math.sqrt(power / (18 * values.length));
}
"""


def weather(page, rain):
    page.get_by_role("button", name="Administrator", exact=True).click()
    page.get_by_label("Weather mode").select_option("manual")
    for label, value in (("Rain mm", rain), ("Snow cm", "0"), ("Cloud cover %", "95"), ("Wind km/h", "0")):
        page.get_by_label(label).fill(str(value))
    page.get_by_role("button", name="Apply sky settings").click()
    expect(page.locator("#sky-state")).to_have_text(f"{'Rain' if rain else 'Overcast'} · manual")
    page.get_by_role("button", name="Observer", exact=True).click()
    page.get_by_role("button", name="Sky", exact=True).click()


def volume(page, amount):
    page.locator("#sky-volume").evaluate("""(slider, value) => {
        slider.value = value;
        slider.dispatchEvent(new Event("input", {bubbles: true}));
    }""", amount)


def rms(page):
    page.wait_for_timeout(1750)
    return page.evaluate(MEASURE)


def footsteps(page):
    return page.evaluate("() => window.scheduledSkyTones.filter(tone => tone === 'triangle').length")


def step(simulation, provider):
    calls = len(provider.calls)
    simulation.admin("step", {})

    def finished():
        state = simulation.snapshot()
        return state if len(provider.calls) > calls and not state["status"]["busy"] else False

    return until(finished)


def within_home(state):
    x, y = resident_position(state)
    left, top, right, bottom = PLACES["home"]["bounds"]
    return left <= x <= right and top <= y <= bottom


def check_browser(page, simulation, provider, output, results):
    expect(page.locator("#connection")).to_have_text("Local world online")
    expect(page.get_by_role("button", name="Enable sound")).to_have_attribute("aria-pressed", "false")
    results["silent_until_enabled"] = page.evaluate("() => !window.skyProbe")
    canvas = page.locator("#map")
    page.wait_for_function("""() => performance.getEntriesByType('resource')
        .some(entry => new URL(entry.name).pathname.startsWith('/api/terrain/'))""")
    weather(page, 0)
    dry_frame = canvas.evaluate("(map) => map.toDataURL()")
    page.get_by_role("button", name="Enable sound").click()
    expect(page.get_by_role("button", name="Mute sound")).to_have_attribute("aria-pressed", "true")
    volume(page, 40)
    results["dry_rms"] = rms(page)

    weather(page, 2)
    results["rain_changes_map_pixels"] = canvas.evaluate("(map) => map.toDataURL()") != dry_frame
    results["rain_at_40_percent_rms"] = rms(page)
    volume(page, 20)
    results["rain_at_20_percent_rms"] = rms(page)
    ratio = results["rain_at_40_percent_rms"] / results["rain_at_20_percent_rms"]
    results["volume_output_ratio"] = ratio
    page.get_by_role("button", name="Mute sound").click()
    results["muted_rms"] = rms(page)
    expect(page.get_by_role("button", name="Enable sound")).to_have_attribute("aria-pressed", "false")
    page.get_by_role("button", name="Enable sound").click()
    expect(page.get_by_role("button", name="Mute sound")).to_have_attribute("aria-pressed", "true")

    step(simulation, provider)
    travelled = step(simulation, provider)
    # A paused move records the destination immediately. The avatar is still inside its original room.
    assert travelled["status"]["paused"] and travelled["place"] == "crossroads" and within_home(travelled)
    terminal = provider.calls[-1]["current_reading_or_document"]
    observed = provider.calls[-1]["sky_outside"]
    assert travelled["sky"]["conditions"] == terminal["conditions"] == observed["conditions"]
    results["terminal_and_resident_observation_match_rain"] = True
    results["paused_journey_inside_rms"] = rms(page)
    results["paused_journey_to_indoor_ratio"] = results["paused_journey_inside_rms"] / results["rain_at_20_percent_rms"]
    assert .75 <= results["paused_journey_to_indoor_ratio"] <= 1.25, results
    assert footsteps(page) == 0

    biome = []
    tick = simulation.ecology.tick

    def observed_tick(world_tick, actors, *, sky):
        biome.append(sky)
        tick(world_tick, actors, sky=sky)

    with simulation.condition:
        simulation.ecology.tick = observed_tick
    simulation.admin("resume", {})
    until(lambda: simulation.snapshot()["activity"]["kind"] != "moving", timeout=12)
    simulation.admin("pause", {})
    assert biome and all(sample["wet"] and sample["conditions"] == terminal["conditions"] for sample in biome)
    results["ecology_received_same_rain"] = True
    results["rain_outside_rms"] = rms(page)
    steps = footsteps(page)
    assert steps > 0
    page.wait_for_timeout(650)
    assert footsteps(page) == steps
    results["footsteps_during_journey"] = steps
    results["footsteps_stopped_after_arrival"] = True
    results["outdoor_to_indoor_ratio"] = results["rain_outside_rms"] / results["rain_at_20_percent_rms"]
    assert results["outdoor_to_indoor_ratio"] >= 3.5, results
    assert results["silent_until_enabled"] and results["rain_changes_map_pixels"], results
    assert results["dry_rms"] < .00002 and results["muted_rms"] < .00002 and 1.65 < ratio < 2.35, results
    page.screenshot(path=output / "rain-audio-fixture.png", full_page=True)
    page.reload()
    expect(page.locator("#connection")).to_have_text("Local world online")
    expect(page.get_by_role("button", name="Enable sound")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#sky-volume")).to_have_value("20")
    results["volume_retained_and_muted_on_reload"] = page.evaluate("() => !window.skyProbe")
    assert results["volume_retained_and_muted_on_reload"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New private evidence directory.")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    started = monotonic()
    report = {"source_commit": command(["git", "rev-parse", "HEAD"]),
              "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
              "measurement": "Windows Chrome headless Web Audio analyser before a zero-gain speaker output",
              "checks": {}, "qualification_completed": False}
    try:
        store = Store(args.output / "world.sqlite3")
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        provider = MockProvider([{"choice": "awaken", "title": "Rowan", "body": "I live by the path."},
                                 {"choice": "forecast"}, {"choice": "move:crossroads"}, {"choice": "idle"}])
        with ExitStack() as scope:
            sim = Simulation(store, provider, LocalArchive())
            scope.callback(sim.stop)
            step(sim, provider)
            server = scope.enter_context(LocalServer(0, sim, ollama_port=1))
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
            worker.start()
            scope.callback(worker.join, 3)
            scope.callback(server.shutdown)
            playwright = scope.enter_context(sync_playwright())
            browser = playwright.chromium.launch(channel="chrome", headless=True, args=["--mute-audio"])
            scope.callback(browser.close)
            page = browser.new_page(viewport={"width": 1440, "height": 990})
            page.add_init_script(AUDIO_PROBE)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(server.origin)
            check_browser(page, sim, provider, args.output, report["checks"])
            report["page_errors"] = errors
            assert not errors, errors
        report["qualification_completed"] = True
    finally:
        report["elapsed_seconds"] = round(monotonic() - started, 2)
        result = json.dumps(report, indent=2) + "\n"
        (args.output / "qualification.json").write_text(result, encoding="utf-8")
        print(result)


if __name__ == "__main__":
    main()
