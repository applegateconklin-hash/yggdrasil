"""Shared Sky, simulated civil time and bounded weather retrieval."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import http.client
import json
import math
from pathlib import Path
from random import Random
from threading import Event, Lock, Thread
from time import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


UTC = timezone.utc
MODES = ("independent", "manual", "shared")
SHARED_SOURCE = "Open-Meteo weather model"
WEATHER_HOST = "api.open-meteo.com"
START = datetime(2000, 3, 20, 8, tzinfo=UTC)
READINGS = {
    "temperature_c": ("temperature_2m", -100, 70),
    "rain_mm": ("rain", 0, 1000),
    "snow_cm": ("snowfall", 0, 300),
    "cloud_pct": ("cloud_cover", 0, 100),
    "wind_kmh": ("wind_speed_10m", 0, 500),
    "wind_degrees": ("wind_direction_10m", 0, 360),
    "visibility_m": ("visibility", 0, 200_000),
    "code": ("weather_code", 0, 99),
}
UNITS = {"temperature_c": "°C", "rain_mm": "mm", "snow_cm": "cm", "cloud_pct": "%",
         "wind_kmh": "km/h", "wind_degrees": "°", "visibility_m": "m"}


class SkyError(ValueError):
    pass


def number(value, minimum, maximum):
    return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum


def private_zone(name):
    if not isinstance(name, str) or len(name) > 80 or not name.strip():
        raise SkyError("Choose an IANA timezone such as America/Los_Angeles.")
    if name == "UTC":
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise SkyError("The configured timezone data is unavailable. Use the documented timezone dependency.") from exc


@dataclass(frozen=True)
class SkySettings:
    latitude: float
    longitude: float
    zone: str
    refresh_seconds: int = 900

    @classmethod
    def from_file(cls, path):
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SkyError("Could not read the private Shared Sky settings.") from exc
        if (not isinstance(payload, dict)
                or payload.keys() - {"latitude", "longitude", "timezone", "refresh_seconds", "allow_noncommercial_provider"}
                or payload.get("allow_noncommercial_provider") is not True):
            raise SkyError("Shared Sky requires explicit consent to the configured noncommercial weather provider.")
        latitude, longitude = payload.get("latitude"), payload.get("longitude")
        if not number(latitude, -89.9, 89.9) or not number(longitude, -180, 180):
            raise SkyError("Choose valid approximate reference coordinates.")
        zone = payload.get("timezone")
        private_zone(zone)
        refresh = payload.get("refresh_seconds", 900)
        if type(refresh) is not int or not 300 <= refresh <= 3600:
            raise SkyError("Shared Sky refresh must be between 300 and 3,600 seconds.")
        return cls(round(latitude, 2), round(longitude, 2), zone, refresh)

    @property
    def key(self):
        source = f"open-meteo-1:{self.latitude:.2f}:{self.longitude:.2f}:{self.zone}"
        return sha256(source.encode()).hexdigest()


def epoch(value):
    if not number(value, 0, 4_102_444_800):
        raise SkyError("The weather provider returned an invalid sample time.")
    return int(value)


def decode_readings(record):
    if not isinstance(record, dict):
        raise SkyError("The weather provider omitted the readings.")
    return {
        key: record.get(source) if number(record.get(source), minimum, maximum) else None
        for key, (source, minimum, maximum) in READINGS.items()
    }


def decode_forecast(payload, fetched_at):
    if not isinstance(payload, dict) or not isinstance(payload.get("current"), dict):
        raise SkyError("The weather provider omitted the current sample.")
    current = payload["current"]
    measured = epoch(current.get("time"))
    values = decode_readings(current)
    if values["temperature_c"] is None or values["code"] is None or measured > fetched_at + 1800:
        raise SkyError("The weather provider returned an incomplete or future sample.")
    interval = current.get("interval")
    if not number(interval, 60, 3600):
        interval = 900
    hourly = payload.get("hourly")
    forecast = []
    if isinstance(hourly, dict) and isinstance(hourly.get("time"), list):
        for i, when in enumerate(hourly["time"][:120]):
            if not number(when, 0, 4_102_444_800):
                continue
            when = epoch(when)
            if when < fetched_at - 3600:
                continue
            record = {}
            for name, _, _ in READINGS.values():
                series = hourly.get(name)
                record[name] = series[i] if isinstance(series, list) and len(series) > i else None
            forecast.append({"sample": when, **decode_readings(record)})
            if len(forecast) >= 12:
                break
    daily = payload.get("daily")
    sun = []
    if isinstance(daily, dict) and isinstance(daily.get("sunrise"), list) and isinstance(daily.get("sunset"), list):
        for rise, set_at in zip(daily["sunrise"][:3], daily["sunset"][:3]):
            if number(rise, 0, 4_102_444_800) and number(set_at, 0, 4_102_444_800):
                rise, set_at = epoch(rise), epoch(set_at)
                if rise < set_at and set_at - rise <= 86_400:
                    sun.append([rise, set_at])
    return {"sample": measured, "retrieved": fetched_at, "interval": interval,
            "conditions": values, "forecast": forecast, "sun": sun}


def fetch_forecast(settings, *, clock=time):
    variables = ",".join(entry[0] for entry in READINGS.values())
    query = urlencode({
        "latitude": f"{settings.latitude:.2f}", "longitude": f"{settings.longitude:.2f}",
        "current": variables, "hourly": variables, "daily": "sunrise,sunset",
        "forecast_days": 2, "timezone": settings.zone, "timeformat": "unixtime",
        "temperature_unit": "celsius", "wind_speed_unit": "kmh", "precipitation_unit": "mm",
    })
    connection = http.client.HTTPSConnection(WEATHER_HOST, timeout=6)
    try:
        connection.request("GET", f"/v1/forecast?{query}", headers={"Accept": "application/json"})
        with connection.getresponse() as reply:
            if reply.status != 200:
                raise SkyError(f"The weather provider returned HTTP {reply.status}.")
            raw = reply.read(196_609)
            if len(raw) > 196_608:
                raise SkyError("The weather response exceeded the size limit.")
        return decode_forecast(json.loads(raw), clock())
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError) as exc:
        raise SkyError("The weather provider could not be reached or read.") from exc
    finally:
        connection.close()


def approximate_sun(local, latitude, longitude):
    day = local.timetuple().tm_yday
    gamma = 2 * math.pi / 365 * (day - 1)
    equation = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                         - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    declination = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
                   - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
                   - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    lat = math.radians(latitude)
    angle = (math.cos(math.radians(90.833)) / (math.cos(lat) * math.cos(declination))
             - math.tan(lat) * math.tan(declination))
    if not -1 < angle < 1:
        return None, None, angle <= -1
    half = math.degrees(math.acos(angle)) * 4
    noon = 720 - 4 * longitude - equation
    utc_midnight = datetime.combine(local.date(), datetime.min.time(), tzinfo=UTC)
    return (utc_midnight + timedelta(minutes=noon - half)).timestamp(), (
        utc_midnight + timedelta(minutes=noon + half)).timestamp(), None


def local_sun(local, settings, data):
    if data:
        for rise, set_at in data["sun"]:
            if datetime.fromtimestamp(rise, local.tzinfo).date() == local.date():
                return rise, set_at, None, "provider"
    rise, set_at, polar = approximate_sun(local, settings.latitude, settings.longitude)
    return rise, set_at, polar, "calculated"


def light(now, rise, set_at, polar=None):
    if polar is not None:
        return (1.0 if polar else .13), polar, False
    distance = min(now - rise, set_at - now)
    daylight = rise <= now < set_at
    dusk = abs(now - set_at) < 2400
    illumination = .13 + .87 * min(1, max(0, (distance + 1700) / 4400))
    return round(illumination, 3), daylight, dusk


def season_for(local, southern):
    season = ("winter", "spring", "summer", "autumn")[((local.month % 12) // 3 + (2 if southern else 0)) % 4]
    phase = ((local.timestamp() - 947182440) / (29.5305888534 * 86400)) % 1
    moons = ("new", "waxing crescent", "first quarter", "waxing gibbous", "full", "waning gibbous", "last quarter",
             "waning crescent")
    return season, {"name": moons[round(8 * phase) % 8], "illuminated": round((1 - math.cos(phase * math.tau)) / 2, 3),
                    "estimate": True}


def simulated(seed, local):
    day = (local.date() - START.date()).days
    rng = Random(f"sky:1:{seed}:{day}:{local.hour // 4}")
    wet = rng.random() < .27
    seasonal = 11 + 9 * math.sin(math.tau * (local.timetuple().tm_yday - 103) / 365)
    temp = round(seasonal + 5 * math.cos(math.tau * (local.hour - 15) / 24) + rng.uniform(-3, 3), 1)
    fog = not wet and 4 <= local.hour < 8 and rng.random() < .36
    snow = wet and temp <= 1
    return {
        "temperature_c": temp, "rain_mm": round(rng.uniform(.1, 2.3), 1) if wet and not snow else 0,
        "snow_cm": round(rng.uniform(.1, 1.1), 1) if snow else 0,
        "cloud_pct": rng.randrange(68, 101) if wet or fog else rng.randrange(6, 70),
        "wind_kmh": rng.randrange(4, 35), "wind_degrees": rng.randrange(360),
        "visibility_m": 440 if fog else 13_000 if wet else 32_000,
        "code": 71 if snow else 61 if wet else 45 if fog else 2,
    }


def conditions_name(conditions):
    code = conditions.get("code")
    if code in {45, 48} or (conditions.get("visibility_m") or 100_000) < 1000:
        return "Fog"
    if (conditions.get("snow_cm") or 0) > 0 or code in {71, 73, 75, 77, 85, 86}:
        return "Snow"
    if (conditions.get("rain_mm") or 0) > 0 or code in {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}:
        return "Rain"
    if code in {0, 1, 2, 3}:
        return ("Clear", "Mostly clear", "Partly cloudy", "Overcast")[int(code)]
    return "Conditions unavailable"


class Sky:
    """Thread-safe latest weather. Network retrieval runs independently of simulation."""

    def __init__(self, seed, settings=None, cache=None, *, clock=time, provider=fetch_forecast):
        self.seed = seed
        self.settings = settings
        self.cache = cache
        self.clock = clock
        self.provider = provider
        self.zone = private_zone(settings.zone) if settings else UTC
        self.lock = Lock()
        self.wake = Event()
        self.stop = Event()
        self.mode = "independent"
        self.report = self.load_cache()
        self.fresh = False
        self.attempted = False
        self.failed = False
        self.worker = None

    def load_cache(self):
        if not self.settings or not self.cache or not self.cache.is_file():
            return None
        try:
            raw = self.cache.read_bytes()
            if len(raw) > 196_608:
                return None
            payload = json.loads(raw)
            data = payload["data"]
            if (payload["reference"] != self.settings.key or not number(data["retrieved"], 0, self.clock() + 300)
                    or not number(data["sample"], 0, self.clock() + 300) or not isinstance(data["conditions"], dict)
                    or not isinstance(data["forecast"], list) or not isinstance(data["sun"], list)):
                return None
            data["conditions"] = {key: value if number(value, minimum, maximum) else None
                                  for key, (_, minimum, maximum) in READINGS.items()
                                  for value in (data["conditions"].get(key),)}
            data["forecast"] = [item for item in data["forecast"][:12] if isinstance(item, dict)
                                and number(item.get("sample"), 0, 4_102_444_800)]
            data["sun"] = [span for span in data["sun"][:3] if isinstance(span, list) and len(span) == 2
                           and all(number(edge, 0, 4_102_444_800) for edge in span) and span[0] < span[1]]
            return data
        except (KeyError, TypeError, OSError, ValueError):
            return None

    def choose(self, mode):
        with self.lock:
            changed = mode != self.mode
            self.mode = mode
            if mode == "shared" and self.settings and self.worker is None:
                self.worker = Thread(target=self.run, name="yggdrasil-sky", daemon=True)
                self.worker.start()
        if changed:
            self.wake.set()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.worker:
            self.worker.join(timeout=2)

    def refresh_once(self):
        try:
            report = self.provider(self.settings, clock=self.clock)
        except SkyError:
            with self.lock:
                self.attempted = self.failed = True
            return False
        with self.lock:
            self.report = report
            self.attempted = self.fresh = True
            self.failed = False
        if self.cache:
            try:
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                temp = self.cache.with_suffix(".pending")
                temp.write_text(json.dumps({"reference": self.settings.key, "data": report}), encoding="utf-8")
                temp.replace(self.cache)
            except OSError:
                # A usable sample remains in memory even if the cache disk is unavailable.
                pass
        return True

    def run(self):
        next_due = 0
        while not self.stop.is_set():
            with self.lock:
                mode = self.mode
            now = self.clock()
            if mode == "shared" and now >= next_due:
                self.refresh_once()
                next_due = self.clock() + self.settings.refresh_seconds
            delay = max(1, min(60, next_due - self.clock())) if mode == "shared" else 60
            self.wake.wait(delay)
            self.wake.clear()

    @staticmethod
    def simulated_local(tick, config):
        anchor = config.get("sky_anchor", {"tick": 0, "elapsed": 0})
        elapsed = anchor["elapsed"] + max(0, tick - anchor["tick"]) * config.get("sky_speed", 1)
        return START + timedelta(seconds=elapsed), elapsed

    def view(self, state):
        config = state["config"]
        mode = config.get("sky_mode", "independent")
        with self.lock:
            report, fresh, failed = self.report, self.fresh, self.failed
        source_age = None
        if mode == "shared" and self.settings:
            now = self.clock()
            local = datetime.fromtimestamp(now, self.zone)
            rise, set_at, polar, sun_source = local_sun(local, self.settings, report)
            age = max(0, now - report["retrieved"]) if report else None
            source_age = max(0, now - report["sample"]) if report else None
            limit = self.settings.refresh_seconds * 2
            usable = report is not None and max(age, source_age) <= limit
            status = ("current" if fresh and not failed else "cached") if usable else ("stale" if report else "unavailable")
            conditions = report["conditions"] if usable else dict.fromkeys(READINGS)
            forecast = [item for item in report["forecast"] if item["sample"] >= now - 1800] if usable else []
            source = SHARED_SOURCE
            southern = self.settings.latitude < 0
        elif mode == "shared":
            now = self.clock()
            local = datetime.fromtimestamp(now).astimezone()
            rise = local.replace(hour=6, minute=0, second=0, microsecond=0).timestamp()
            set_at = local.replace(hour=19, minute=0, second=0, microsecond=0).timestamp()
            polar, sun_source, age = None, "display fallback", None
            southern = False
            status = "unavailable"
            source = "Shared Sky reference unavailable"
            conditions = dict.fromkeys(READINGS)
            forecast = []
        else:
            local, _ = self.simulated_local(state["tick"], config)
            now = local.timestamp()
            rise = local.replace(hour=6, minute=0, second=0, microsecond=0).timestamp()
            set_at = local.replace(hour=19, minute=0, second=0, microsecond=0).timestamp()
            polar, sun_source, age = None, "simulated", None
            southern = False
            status = "manual" if mode == "manual" else "simulated"
            source = "Manual preset" if mode == "manual" else "Midgard simulation"
            conditions = simulated(self.seed, local)
            if mode == "manual":
                conditions.update(config.get("sky_manual", MANUAL_DEFAULTS))
            forecast = []
        illumination, day, dusk = light(now, rise, set_at, polar)
        season, moon = season_for(local, southern)
        clouds = conditions["cloud_pct"] or 0
        return {
            "mode": mode, "status": status, "source": source, "civil": local.isoformat(timespec="seconds"),
            "clock_epoch": now, "speed": config.get("sky_speed", 1) if mode != "shared" else 1,
            "sunrise": iso(rise, local.tzinfo), "sunset": iso(set_at, local.tzinfo), "sun_source": sun_source,
            "illumination": round(illumination * (1 - .3 * clouds / 100), 3),
            "daylight": day, "dusk": dusk or abs((now - rise) if rise else math.inf) < 1800,
            "wet": (conditions["rain_mm"] or 0) > 0 or (conditions["snow_cm"] or 0) > 0,
            "label": conditions_name(conditions), "conditions": conditions, "units": UNITS,
            "sample": iso(report["sample"], UTC) if mode == "shared" and report else None,
            "retrieved": iso(report["retrieved"], UTC) if mode == "shared" and report else None,
            "sample_age_seconds": round(source_age) if source_age is not None else None,
            "retrieved_age_seconds": round(age) if age is not None else None,
            "forecast": [{**item, "civil": iso(item["sample"], local.tzinfo)} for item in forecast],
            "season": season, "moon": moon,
        }


def iso(epoch_seconds, zone):
    return datetime.fromtimestamp(epoch_seconds, zone).isoformat(timespec="seconds") if epoch_seconds is not None else None


MANUAL_DEFAULTS = {"temperature_c": 14, "rain_mm": 0, "snow_cm": 0, "cloud_pct": 20, "wind_kmh": 8,
                   "wind_degrees": 0, "visibility_m": 30_000, "code": 2}


def config_update(old, tick, request, has_reference):
    if not request or request.keys() - {"mode", "speed", "manual"}:
        raise SkyError("Choose a sky mode, world-clock speed, or manual conditions.")
    mode = request.get("mode", old.get("sky_mode", "independent"))
    if mode not in MODES or (mode == "shared" and not has_reference):
        raise SkyError("Shared Sky requires the private weather reference and provider authorization.")
    speed = request.get("speed", old.get("sky_speed", 1))
    if type(speed) is not int or not 1 <= speed <= 120:
        raise SkyError("World-clock speed must be an integer from 1 to 120.")
    manual = request.get("manual", old.get("sky_manual", MANUAL_DEFAULTS))
    if (not isinstance(manual, dict) or manual.keys() - READINGS.keys()
            or any(not number(value, READINGS[key][1], READINGS[key][2]) for key, value in manual.items())):
        raise SkyError("Use valid numeric values for manual weather.")
    _, seconds = Sky.simulated_local(tick, old)
    return old | {"sky_mode": mode, "sky_speed": speed, "sky_manual": MANUAL_DEFAULTS | manual,
                  "sky_anchor": {"tick": tick, "elapsed": seconds}}
