// Lighting and original synthesized sound from the authoritative sky snapshot.
export function paintSky(ctx, width, height, sky, tick, still = false) {
  if (!sky) return;
  const light = sky.illumination;
  const amount = Math.min(.63, Math.max(0, (1 - light) * .7));
  const fog = sky.label === "Fog";
  const rain = sky.label === "Rain";
  const snow = sky.label === "Snow";
  ctx.save();
  if (amount > .015) {
    const shade = ctx.createLinearGradient(0, 0, 0, height);
    const [r, g, b] = sky.dusk ? [44, 32, 64] : [17, 27, 59];
    shade.addColorStop(0, `rgba(${r},${g},${b},${amount})`);
    shade.addColorStop(1, `rgba(${r + 10},${g + 11},${b + 7},${amount * .78})`);
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, width, height);
  }
  if (fog) {
    const opacity = .21 + (1 - Math.min(1, (sky.conditions.visibility_m ?? 700) / 1200)) * .27;
    const mist = ctx.createLinearGradient(0, 0, 0, height);
    mist.addColorStop(0, `rgba(208,222,215,${opacity * .7})`);
    mist.addColorStop(.68, `rgba(193,209,204,${opacity})`);
    mist.addColorStop(1, `rgba(206,224,226,${opacity * .85})`);
    ctx.fillStyle = mist;
    ctx.fillRect(0, 0, width, height);
  } else if (rain || snow) {
    const wind = (sky.conditions.wind_kmh ?? 0) / 8;
    const scale = rain ? 375 : 37;
    const time = still ? 2 : tick;
    ctx.beginPath();
    for (let i = 0; i < (rain ? 98 : 83); i++) {
      const x = (i * 191.7 + time * Math.sign(wind) * Math.min(42, wind * 5) + width * 1000) % width;
      const y = (i * i * 7.73 + time * (scale + (i % 5) * 13)) % height;
      if (rain) {
        ctx.moveTo(x, y);
        ctx.lineTo(x + 4 + wind, y + 15 + i % 6);
      } else {
        ctx.moveTo(x, y);
        ctx.arc(x, y, 1.1 + i % 5 * .2, 0, Math.PI * 2);
      }
    }
    if (rain) {
      ctx.lineWidth = 1.15;
      ctx.strokeStyle = "rgba(201,222,232,.45)";
      ctx.stroke();
    } else {
      ctx.fillStyle = "rgba(243,247,237,.7)";
      ctx.fill();
    }
  }
  ctx.restore();
}

const defaultVolume = .22;

export function createAmbientAudio({control, slider, report}) {
  let context, master, rain, water, wind;
  let enabled = false, volume = defaultVolume, lastVisitor, lastFoot = 0, nextBird = 0, nextInsect = 0;
  try {
    const saved = localStorage.getItem("yggdrasil.volume");
    if (saved !== null && Number.isFinite(Number(saved))) volume = Math.min(.65, Math.max(0, Number(saved)));
  } catch { /* Settings storage is optional. */ }
  slider.value = String(Math.round(volume * 100));

  function filteredNoise(buffer, frequency, resonance) {
    const source = context.createBufferSource();
    const filter = context.createBiquadFilter();
    const gain = context.createGain();
    source.buffer = buffer;
    source.loop = true;
    filter.type = "bandpass";
    filter.frequency.value = frequency;
    filter.Q.value = resonance;
    gain.gain.value = 0;
    source.connect(filter).connect(gain).connect(master);
    source.start();
    return {gain, filter};
  }

  function start() {
    if (context) return;
    context = new AudioContext();
    master = context.createGain();
    master.gain.value = 0;
    master.connect(context.destination);
    const buffer = context.createBuffer(1, context.sampleRate * 3, context.sampleRate);
    const data = buffer.getChannelData(0);
    let low = 0;
    for (let i = 0; i < data.length; i++) {
      low = low * .68 + (Math.random() * 2 - 1) * .32;
      data[i] = low;
    }
    rain = filteredNoise(buffer, 1800, .5);
    water = filteredNoise(buffer, 880, .7);
    wind = filteredNoise(buffer, 330, .42);
  }

  function level(gain, value) {
    gain.gain.setTargetAtTime(value, context.currentTime, .16);
  }

  function tone(from, to, peak, duration, shape = "sine", delay = 0) {
    const clock = context.currentTime + delay;
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    oscillator.type = shape;
    oscillator.frequency.setValueAtTime(from, clock);
    oscillator.frequency.exponentialRampToValueAtTime(to, clock + duration);
    gain.gain.setValueAtTime(.0001, clock);
    gain.gain.exponentialRampToValueAtTime(peak, clock + .025);
    gain.gain.exponentialRampToValueAtTime(.0001, clock + duration);
    oscillator.connect(gain).connect(master);
    oscillator.start(clock);
    oscillator.stop(clock + duration + .015);
    oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
  }

  control.addEventListener("click", async () => {
    try {
      start();
      enabled = !enabled;
      if (enabled) await context.resume();
      level(master, enabled ? volume : 0);
      control.setAttribute("aria-pressed", String(enabled));
      control.textContent = enabled ? "Mute sound" : "Enable sound";
    } catch {
      enabled = false;
      report("Sound is unavailable in this browser.");
    }
  });
  slider.addEventListener("input", () => {
    volume = Number(slider.value) / 100;
    if (context && enabled) level(master, volume);
    try { localStorage.setItem("yggdrasil.volume", String(volume)); }
    catch { /* Settings storage is optional. */ }
  });
  document.addEventListener("visibilitychange", () => {
    if (context) level(master, enabled && !document.hidden ? volume : 0);
  });

  return function update(state, world, mode, resident) {
    if (!context || !state?.sky || !enabled || !resident) return;
    level(master, document.hidden ? 0 : volume);
    if (document.hidden) return;
    const sky = state.sky;
    const visitor = mode === "visitor" && state.visitor.active ? state.visitor : null;
    const person = visitor ?? resident;
    const indoors = Object.values(world.places).some(place =>
      ["The Hearth", "The Archive", "The Foundry"].includes(place.name) &&
      person.x >= place.bounds[0] && person.y >= place.bounds[1] &&
      person.x <= place.bounds[2] && person.y <= place.bounds[3]);
    const shelter = indoors ? .21 : 1;
    const center = 1490 + 77 * Math.sin(person.y / 305) + 44 * Math.sin(person.y / 156);
    const river = Math.max(0, 1 - Math.abs(person.x - center) / 340);
    level(water.gain, river * .24 * shelter);
    level(rain.gain, sky.label === "Rain" ? Math.min(.4, .08 + (sky.conditions.rain_mm ?? 0) * .13) * shelter : 0);
    level(wind.gain, Math.min(.28, (sky.conditions.wind_kmh ?? 0) / 85) * shelter);

    const time = context.currentTime;
    const walking = resident.walking && (!visitor || Math.hypot(visitor.x - resident.x, visitor.y - resident.y) < 180);
    const adjacentBird = !indoors && !state.status.paused && state.wildlife.some(animal => animal.species === "songbird"
      && Math.hypot(animal.x - person.x, animal.y - person.y) < 180 && animal.state !== "rest");
    if (adjacentBird && sky.daylight && time >= nextBird) {
      nextBird = time + 7 + Math.random() * 4;
      tone(2240, 2780, .08, .13);
      tone(2800, 1780, .07, .17, "sine", .16);
    }
    if (!indoors && !sky.daylight && !sky.wet && !state.status.paused && time >= nextInsect) {
      nextInsect = time + 3 + Math.random() * 3;
      tone(3800, 3700, .019, .075);
      tone(3980, 3670, .016, .07, "sine", .13);
    }
    const moved = visitor && lastVisitor && Math.hypot(visitor.x - lastVisitor.x, visitor.y - lastVisitor.y) > 1;
    if ((walking || moved) && time - lastFoot > .27) {
      lastFoot = time;
      tone(132, 46, .13, .12, "triangle");
    }
    lastVisitor = visitor;
  };
}
