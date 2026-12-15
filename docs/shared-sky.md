# Shared Sky

Independent weather works offline and is the default. Use **Administrator → Shared Sky** to select a mode or change the simulation clock. The **Sky** panel shows conditions, source, sample and retrieval times, season, approximate moon phase, sunrise, sunset and the available short forecast. The inhabitant can consult weather at the home terminal.

| Mode | Clock and source |
| --- | --- |
| Independent weather | Seeded weather and simulated civil time. Choose a clock speed from 1 to 120. Changing speed keeps the current clock position. |
| Manual experiment | Enter temperature, precipitation, cloud cover, wind and visibility. Changes feed the same scene, ecology and resident observation used in other modes. |
| Shared Sky | A private approximate reference sets civil time and daylight-saving rules. Weather comes from the Open-Meteo model and refreshes in the background. |

Weather layers follow the available readings. During provider outages the panel distinguishes cached, stale and unavailable conditions. Stale readings retain their timestamps and stop driving rain, snow, wildlife or forecasts. Shared civil time continues using the configured timezone. Sunrise and sunset use provider data if available and an astronomical approximation otherwise. Moon phase is an approximate calculation.

Use **Enable sound** and the volume control under the map. Sound starts muted. It uses original browser synthesis for weather, water, nearby birds, ambient insects and movement. Mail and conversation never turn audio on.

## Optional private weather reference

A project-local `data/sky.json` enables the Shared Sky choice on the next approved backend launch. Keep the file and location out of Git. The CLI supports `--sky-config` for an alternate deployment-local file. A Windows Python installation missing IANA zone data can use the optional `tzdata` package installed for the interpreter running YGGDRASIL.

The coordinates below are a public test location. Replace them with the approved approximate reference. Two decimal places are enough. YGGDRASIL uses no GPS and needs no address.

```json
{
  "latitude": 47.38,
  "longitude": 8.54,
  "timezone": "Europe/Zurich",
  "refresh_seconds": 900,
  "allow_noncommercial_provider": true
}
```

Only enable the named noncommercial provider for eligible use. The fixed HTTPS request sends the approximate coordinates, timezone and weather fields to Open-Meteo. The provider also sees the outbound network address. No identity, conversation, private archive or model context is sent. Switch back to Independent or Manual to stop scheduled requests. See the [forecast API](https://open-meteo.com/en/docs) and [usage terms and attribution](https://open-meteo.com/en/terms).

The shared mode was checked with a live model-data response for the public Zurich fixture. Chrome's synthesized output was measured for indoor and outdoor rain, walking, volume and mute on a disposable world. The owner reference and physical listening remain unverified. [Shared Sky qualification](../evidence/v1/M10/shared-sky-audio.md).
