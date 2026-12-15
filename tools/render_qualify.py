"""Measure frame timing and live updates while panning the real disposable world."""

import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path
from statistics import median
from threading import Thread
from time import monotonic

from playwright.sync_api import expect, sync_playwright

from tests.support import MockProvider, until
from tools.smoke import command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


FRAME_PROBE = """
window.mapFrames = [];
const requestFrame = window.requestAnimationFrame.bind(window);
window.requestAnimationFrame = callback => {
  if (callback.name !== "draw") return requestFrame(callback);
  return requestFrame(time => {
    const started = performance.now();
    callback(time);
    if (window.collectMapFrames) window.mapFrames.push([time, performance.now() - started]);
  });
};
"""


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def measure(browser, origin, simulation, seconds, *, mobile):
    size = {"width": 390, "height": 844} if mobile else {"width": 1440, "height": 990}
    context = browser.new_context(viewport=size, is_mobile=mobile, has_touch=mobile,
                                  device_scale_factor=2 if mobile else 1)
    with ExitStack() as scope:
        scope.callback(context.close)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        idle = page.evaluate("""() => new Promise(resolve => {
            const marks = [];
            function observe(time) {
                marks.push(time);
                if (time - marks[0] < 1200) requestAnimationFrame(observe);
                else resolve(marks.slice(1).map((mark, i) => mark - marks[i]));
            }
            requestAnimationFrame(observe);
        })""")
        idle_period = median(idle)
        page.add_init_script(FRAME_PROBE)
        page.goto(origin)
        expect(page.locator("#connection")).to_have_text("Local world online")
        expect(page.get_by_role("heading", name="Rowan", exact=True)).to_be_visible()
        for _ in range(3):
            page.get_by_role("button", name="Zoom out").click()
        canvas = page.locator("#map")
        canvas.scroll_into_view_if_needed()
        rect = canvas.bounding_box()
        height = min(rect["y"] + rect["height"], size["height"]) - rect["y"]
        page.wait_for_function("""() => performance.getEntriesByType('resource')
            .some(entry => new URL(entry.name).pathname.startsWith('/api/terrain/'))""")
        warm_chunks = page.evaluate("""() => performance.getEntriesByType('resource')
            .filter(entry => new URL(entry.name).pathname.startsWith('/api/terrain/')).map(entry => entry.name)""")

        cdp = context.new_cdp_session(page)

        def touch(kind, x=0, y=0):
            points = [] if kind == "touchEnd" else [{"x": x, "y": y, "id": 1}]
            cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

        initial = simulation.snapshot()["ecology"]["transitions"]
        page.evaluate("""() => {
            window.mapFrames.length = 0;
            window.collectMapFrames = true;
            window.mapStart = performance.now();
        }""")
        started = monotonic()
        swipes = ((.87, .62, .15, .38), (.85, .60, .14, .39), (.18, .45, .86, .62), (.18, .42, .86, .63),
                  (.19, .32, .84, .67), (.18, .40, .86, .62), (.85, .66, .14, .32), (.85, .64, .14, .37))
        completed = 0
        while monotonic() - started < seconds:
            x0, y0, x1, y1 = swipes[completed % len(swipes)]
            x0, x1 = (rect["x"] + x * rect["width"] for x in (x0, x1))
            y0, y1 = (rect["y"] + y * height for y in (y0, y1))
            if mobile:
                touch("touchStart", x0, y0)
            else:
                page.mouse.move(x0, y0)
                page.mouse.down()
            try:
                sweep_start = monotonic()
                while (elapsed := monotonic() - sweep_start) < 2.6 and monotonic() - started < seconds:
                    position = elapsed / 2.6
                    x, y = x0 + position * (x1 - x0), y0 + position * (y1 - y0)
                    if mobile:
                        touch("touchMove", x, y)
                    else:
                        page.mouse.move(x, y)
                    page.wait_for_timeout(45)
            finally:
                if mobile:
                    touch("touchEnd")
                else:
                    page.mouse.up()
            completed += 1
        observed = page.evaluate("""() => {
            window.collectMapFrames = false;
            const entries = performance.getEntriesByType('resource');
            return {
                elapsed: performance.now() - window.mapStart,
                frames: window.mapFrames,
                states: entries.filter(entry => new URL(entry.name).pathname === '/api/state'
                    && entry.startTime >= window.mapStart).map(entry => [entry.responseEnd, entry.decodedBodySize]),
                terrain: entries.filter(entry => new URL(entry.name).pathname.startsWith('/api/terrain/'))
                    .map(entry => entry.name)
            };
        }""")
        expect(page.locator("#connection")).to_have_text("Local world online")
        final = simulation.snapshot()["ecology"]
        frames, states = observed["frames"], observed["states"]
        if len(frames) < 2 or len(states) < 2 or errors:
            raise RuntimeError(f"Incomplete renderer measurement. Frames {len(frames)}, states {len(states)}, errors {errors}.")
        fresh_chunks = len(set(observed["terrain"]) - set(warm_chunks))
        if fresh_chunks == 0 or final["transitions"] <= initial:
            raise RuntimeError("Panning did not load new terrain or ecology did not progress.")
        intervals = [second[0] - first[0] for first, second in zip(frames, frames[1:])]
        gap = [second[0] - first[0] for first, second in zip(states, states[1:])]
        sizes = [event[1] for event in states]
        return {
            "viewport": size, "touch_emulated": mobile, "device_pixel_ratio": 2 if mobile else 1,
            "elapsed_seconds": round(observed["elapsed"] / 1000, 3),
            "swipes": completed, "new_terrain_chunks": fresh_chunks, "draw_calls": len(frames),
            "draws_per_second": round(1000 * len(frames) / observed["elapsed"], 2),
            "frame_interval_p95_ms": round(percentile(intervals, .95), 2),
            "draw_callback_p95_ms": round(percentile([frame[1] for frame in frames], .95), 2),
            "idle_callback_hz": round(1000 / idle_period, 2),
            "estimated_missed_idle_cadence_frames": sum(max(0, round(delta / idle_period) - 1) for delta in intervals),
            "completed_state_responses": len(states), "response_gap_p95_ms": round(percentile(gap, .95), 2),
            "response_gap_max_ms": round(max(gap), 2), "decoded_snapshot_median_bytes": median(sizes),
            "decoded_snapshot_max_bytes": max(sizes), "ecology_transitions": final["transitions"] - initial,
            "ecology_peak_update_ms": final["peak_update_ms"], "page_errors": errors,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New local qualification directory.")
    parser.add_argument("--seconds", type=float, default=60, help="Per viewport. Short runs rehearse the driver.")
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or not 3 <= args.seconds <= 300:
        parser.error("Choose 3–300 seconds per viewport.")
    args.output.mkdir(parents=True)
    report = {"source_commit": command(["git", "rev-parse", "HEAD"]),
              "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
              "input": "Chrome input events on a headless Windows browser with deterministic cognition",
              "frame_metric": "Renderer draw callback cadence, with missed frames estimated against a blank-page baseline",
              "target_seconds_per_viewport": args.seconds}
    with ExitStack() as scope:
        store = Store(args.output / "world.sqlite3")
        scope.callback(store.close)
        provider = MockProvider([{"choice": "awaken", "title": "Rowan", "body": "I live by the woodland."}])
        simulation = Simulation(store, provider, LocalArchive())
        scope.callback(simulation.stop)
        until(lambda: simulation.snapshot()["identity"], timeout=8)
        server = scope.enter_context(LocalServer(0, simulation, ollama_port=1))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        scope.callback(worker.join, 3)
        scope.callback(server.shutdown)
        playwright = scope.enter_context(sync_playwright())
        browser = playwright.chromium.launch(channel="chrome")
        scope.callback(browser.close)
        for name, mobile in (("desktop", False), ("touch_emulated", True)):
            report[name] = measure(browser, server.origin, simulation, args.seconds, mobile=mobile)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
