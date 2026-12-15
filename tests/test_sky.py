from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from tests.support import MockProvider, until
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.sky import Sky, SkyError, SkySettings, config_update, decode_forecast, private_zone
from yggdrasil.store import Store


def reading(sample):
    midnight = sample // 86_400 * 86_400
    return {"current": {"time": sample, "interval": 900, "temperature_2m": 9.5, "weather_code": 63,
                        "rain": 1.5, "cloud_cover": 82, "wind_speed_10m": 14},
            "hourly": {"time": [sample, sample + 3600, "malformed"], "temperature_2m": [9.5, 10],
                       "weather_code": [63, 61], "rain": [1.5, .7]},
            "daily": {"sunrise": [midnight + 21_600], "sunset": [midnight + 64_800]}}


class SkyTests(unittest.TestCase):
    def test_boundaries_fresh_cache_and_staleness(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "sky.json"
            sample = 1_797_309_900
            now = [sample + 240]
            settings = SkySettings(45, -110, "UTC")
            def provider(_settings, *, clock):
                return decode_forecast(reading(sample), clock())
            sky = Sky(919, settings, cache, clock=lambda: now[0], provider=provider)
            state = {"tick": 0, "config": {"sky_mode": "shared"}}
            self.assertEqual(sky.view(state)["status"], "unavailable")
            self.assertTrue(sky.refresh_once())
            fresh = sky.view(state)
            self.assertEqual(fresh["status"], "current")
            self.assertEqual(fresh["label"], "Rain")
            self.assertTrue(fresh["wet"])
            self.assertEqual(len(fresh["forecast"]), 2)
            self.assertIsNone(fresh["conditions"]["visibility_m"])
            self.assertEqual(fresh["sun_source"], "provider")
            self.assertNotIn("latitude", str(fresh))
            recovered = Sky(919, settings, cache, clock=lambda: now[0], provider=provider)
            self.assertEqual(recovered.view(state)["status"], "cached")
            self.assertEqual(recovered.view(state)["conditions"], fresh["conditions"])
            now[0] += 2000
            stale = recovered.view(state)
            self.assertEqual(stale["status"], "stale")
            self.assertEqual(stale["forecast"], [])
            self.assertFalse(stale["wet"])
            self.assertIsNone(stale["conditions"]["temperature_c"])
            other_site = Sky(919, SkySettings(46, -110, "UTC"), cache, clock=lambda: now[0], provider=provider)
            self.assertEqual(other_site.view(state)["status"], "unavailable")

    def test_manual_and_independent_stay_offline_with_continuous_speed(self):
        sky = Sky(71)
        config = {}
        state = {"tick": 120, "config": config}
        old = sky.view(state)
        self.assertEqual(old["status"], "simulated")
        new = config_update(config, state["tick"], {"mode": "manual", "speed": 20,
                                                   "manual": {"snow_cm": .6, "code": 71}}, False)
        state["config"] = new
        self.assertEqual(sky.view(state)["civil"], old["civil"])
        state["tick"] += 3
        changed = sky.view(state)
        self.assertEqual(changed["clock_epoch"] - old["clock_epoch"], 60)
        self.assertEqual(changed["status"], "manual")
        self.assertEqual(changed["label"], "Snow")
        self.assertTrue(changed["wet"])
        with self.assertRaises(SkyError):
            config_update(new, state["tick"], {"mode": "shared"}, False)

    def test_malformed_weather_and_timezone_settings(self):
        now = 1_797_309_900
        invalid = reading(now)
        invalid["current"]["temperature_2m"] = float("nan")
        with self.assertRaises(SkyError):
            decode_forecast(invalid, now)
        config = SkySettings(47.38, 8.54, "Europe/Zurich")
        zone = private_zone(config.zone)
        january = datetime(2026, 1, 2, tzinfo=timezone.utc).astimezone(zone)
        july = datetime(2026, 7, 2, tzinfo=timezone.utc).astimezone(zone)
        self.assertEqual((july.utcoffset() - january.utcoffset()).total_seconds(), 3600)

    def test_same_sky_reaches_observer_ecology_and_terminal(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "weather.sqlite3")
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=True, retries=0)
                store.save(db, state)
            provider = MockProvider([
                {"choice": "awaken", "title": "Cedar", "body": "I like staying at home."},
                {"choice": "forecast"}, {"choice": "idle"},
            ])
            sim = Simulation(store, provider, LocalArchive())
            try:
                sim.admin("sky", {"mode": "manual", "manual": {"rain_mm": 2, "code": 63, "temperature_c": 10}})
                for index in range(3):
                    sim.admin("step", {})
                    until(lambda: len(provider.calls) > index and not sim.snapshot()["status"]["busy"])
                observer = sim.snapshot(mode="observer")
                perception = provider.calls[-1]
                self.assertEqual(observer["sky"]["label"], "Rain")
                self.assertEqual(observer["sky"]["conditions"], perception["sky_outside"]["conditions"])
                terminal = perception["current_reading_or_document"]
                self.assertEqual(terminal["conditions"], observer["sky"]["conditions"])
                self.assertEqual(terminal["status"], "manual")
                first_tick = sim.ecology.tick
                received = []
                def intercept(tick, actors, *, sky):
                    received.append(sky["wet"])
                    first_tick(tick, actors, sky=sky)
                sim.ecology.tick = intercept
                sim.admin("resume", {})
                self.assertTrue(until(lambda: bool(received and received[-1])))
            finally:
                sim.stop()
