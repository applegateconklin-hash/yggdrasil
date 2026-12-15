const WIDTH = 1156, HEIGHT = 800;
const TAU = Math.PI * 2;
const palette = {
  home: ["#8d6a4d", "#aa805a", "#c59b69"], library: ["#6c6050", "#98856a", "#bbaa87"],
  garden: ["#566044", "#6f7751", "#99a36d"], workshop: ["#7d624e", "#9e7756", "#bb916a"],
};
const mapIcons = {
  bed: "▰", desk: "▤", bookshelf: "▥", terminal: "▣", chest: "▴", shelves: "▥",
  reading_table: "▤", bench: "▰", pond: "≈", workbench: "▧", gate: "⌂",
};
const activityIcons = {
  reading: "▤", writing: "✎", researching: "⌕", resting: "☾", moving: "›",
  conversing: "❞", exploring: "◉", reflecting: "◇", creating: "✦", idle: "·",
};
const reduced = matchMedia("(prefers-reduced-motion: reduce)");

function box(ctx, x, y, w, h, r, fill, stroke, line = 1) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = line; ctx.stroke(); }
}
function ellipse(ctx, x, y, rx, ry, fill, stroke, line = 1) {
  ctx.beginPath(); ctx.ellipse(x, y, rx, ry, 0, 0, TAU);
  ctx.fillStyle = fill; ctx.fill();
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = line; ctx.stroke(); }
}
function line(ctx, dots, width, color) {
  ctx.beginPath(); ctx.moveTo(...dots[0]);
  dots.slice(1).forEach(dot => ctx.lineTo(...dot));
  ctx.lineJoin = "round"; ctx.lineCap = "round"; ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke();
}
function label(ctx, value, x, y, color, font = '600 15px "Segoe UI"') {
  ctx.font = font; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = color;
  ctx.fillText(value, x, y);
}
function rng() {
  let seed = 18731;
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}
function randomColor(random, colors) { return colors[Math.floor(random() * colors.length)]; }

function tree(ctx, x, y, size, random) {
  const shade = randomColor(random, ["#435640", "#4d644a", "#53694c", "#66754f", "#3d5845"]);
  ellipse(ctx, x + size * .32, y + size * .38, size * .95, size * .68, "#1d2c2470");
  ellipse(ctx, x, y, size, size * .86, "#2f4133");
  for (const [dx, dy, r] of [[-.38, -.08, .57], [.35, -.16, .62], [0, -.39, .65], [.1, .17, .65]]) {
    ellipse(ctx, x + dx * size, y + dy * size, size * r, size * r * .88, shade, "#34483666");
  }
  for (let i = 0; i < 8; i++) {
    const dx = (random() - .5) * size * 1.2, dy = (random() - .6) * size;
    ellipse(ctx, x + dx, y + dy, 2 + random() * 3, 1.1 + random() * 2, "#c5ca8350");
  }
}
function building(ctx, place, key, random) {
  const [x, y, right, bottom] = place.bounds;
  const w = right - x, h = bottom - y;
  const [wall, floor, trim] = palette[key];
  box(ctx, x + 9, y + 13, w, h, 9, "#182a2280");
  box(ctx, x, y, w, h, 9, wall, "#49392e", 3);
  box(ctx, x + 13, y + 13, w - 26, h - 26, 5, floor, trim, 3);
  ctx.save();
  ctx.beginPath(); ctx.roundRect(x + 15, y + 15, w - 30, h - 30, 4); ctx.clip();
  for (let row = 24; row < h - 13; row += 13) {
    line(ctx, [[x + 13, y + row], [right - 13, y + row]], 1, "#34272055");
    for (let col = 22 + random() * 58; col < w; col += 72) {
      line(ctx, [[x + col, y + row], [x + col, y + row + 13]], 1, "#3d2d2844");
      line(ctx, [[x + col + 8, y + row + 5], [x + col + 27, y + row + 5]], 1, "#ead4a52c");
    }
  }
  ctx.restore();
  for (const dx of [42, w - 89]) {
    box(ctx, x + dx, y + 2, 48, 9, 2, "#91a895", "#3f4c42", 2);
    line(ctx, [[x + dx + 24, y + 1], [x + dx + 24, y + 12]], 2, "#4d5346");
  }
  const door = key === "workshop" ? y : bottom;
  box(ctx, place.x - 28, door - 7, 56, 15, 3, "#bd9b71", "#584d3e", 2);
  for (let i = -19; i < 25; i += 9) line(ctx, [[place.x + i, door - 5], [place.x + i, door + 5]], 1, "#6f604d");
}
function garden(ctx, place, random) {
  const [x, y, r, b] = place.bounds;
  box(ctx, x + 4, y + 10, r - x, b - y, 36, "#2233299c");
  box(ctx, x, y, r - x, b - y, 33, "#75805a", "#a3a681", 3);
  box(ctx, x + 10, y + 10, r - x - 20, b - y - 20, 23, "#69774f", "#526247", 2);
  line(ctx, [[256, 473], [256, 572], [202, 572], [202, 632]], 25, "#af9a72");
  ellipse(ctx, 324, 551, 54, 31, "#77775c", "#b1ad8a", 3);
  ellipse(ctx, 324, 551, 46, 24, "#477779", "#365d5c", 2);
  for (let i = 0; i < 8; i++) {
    const sx = 290 + random() * 58, sy = 542 + random() * 18;
    line(ctx, [[sx, sy], [sx + 8, sy]], 1.4, "#99bdb0");
  }
  for (const [px, py, width] of [[139, 501, 72], [137, 541, 78], [281, 607, 101], [278, 636, 107]]) {
    box(ctx, px, py, width, 17, 6, "#564b37", "#8d8058", 2.5);
    for (let i = 8; i < width - 5; i += 10) {
      ellipse(ctx, px + i, py + 9, 4, 4, randomColor(random, ["#c8a66d", "#a6b774", "#d48f76", "#708d53"]));
    }
  }
  tree(ctx, 125, 626, 17, random);
  tree(ctx, 392, 493, 22, random);
  tree(ctx, 400, 650, 20, random);
}
function rug(ctx, x, y, w, h, base) {
  box(ctx, x, y, w, h, 5, base, "#c0a07b", 2);
  box(ctx, x + 7, y + 6, w - 14, h - 12, 3, null, "#e0c39b80", 1.8);
  for (let i = x + 4; i < x + w - 2; i += 7) line(ctx, [[i, y + h], [i, y + h + 5]], 1.1, "#d4b289");
}
function furniture(ctx) {
  rug(ctx, 202, 207, 97, 65, "#866051");
  rug(ctx, 810, 207, 167, 71, "#706b59");
  rug(ctx, 869, 568, 132, 62, "#84634c");
  box(ctx, 139, 143, 49, 75, 5, "#584538", "#392c24", 3);
  box(ctx, 144, 151, 39, 60, 4, "#a3ad92", "#d2c6ab", 2);
  box(ctx, 147, 154, 32, 16, 3, "#e1cfac");
  box(ctx, 147, 194, 32, 15, 3, "#6d846e");
  for (const [x, y, w] of [[327, 145, 58], [774, 142, 96], [890, 139, 106], [974, 280, 55]]) {
    box(ctx, x, y, w, 26, 3, "#5d4233", "#392e26", 2.5);
    for (let i = 5; i < w - 5; i += 7) box(ctx, x + i, y + 4, 4, 17, 1, ["#c59170", "#bbc19a", "#8caba4", "#b9985f"][i % 4]);
  }
  for (const [x, y, w, h] of [[291, 224, 65, 62], [822, 230, 91, 47], [847, 506, 124, 48],
      [784, 543, 47, 78], [157, 584, 58, 24], [145, 268, 46, 33]]) {
    box(ctx, x + 4, y + 6, w, h, 4, "#35291f5c");
    box(ctx, x, y, w, h, 4, "#7b573d", "#46372d", 2);
    box(ctx, x + 4, y + 4, w - 8, h - 8, 3, "#ad825d", "#cc9e6e", 1.5);
  }
  box(ctx, 301, 223, 40, 27, 3, "#38433d", "#242f2a", 3);
  box(ctx, 305, 227, 32, 17, 2, "#83a791");
  line(ctx, [[309, 232], [317, 232]], 1.5, "#cae2b3");
  box(ctx, 306, 249, 30, 6, 2, "#424b42");
  box(ctx, 326, 264, 15, 12, 1, "#d9c897");
  box(ctx, 876, 244, 22, 15, 2, "#ded0a5");
  line(ctx, [[886, 245], [886, 258]], 1, "#807358");
  for (const x of [860, 867, 873, 934, 943]) line(ctx, [[x, 520], [x + 5, 534]], 3, "#554c46");
  for (const [x, y] of [[133, 312], [388, 315], [767, 110], [1013, 316], [1024, 636]]) {
    ellipse(ctx, x, y, 15, 13, "#5f4c3e", "#655c42", 2);
    ellipse(ctx, x - 4, y - 2, 7, 10, "#69824f", "#89a06b");
    ellipse(ctx, x + 4, y - 3, 7, 8, "#84995c");
  }
}
function gate(ctx) {
  box(ctx, 540, 714, 77, 35, 7, "#666855", "#b0a380", 2);
  for (const x of [548, 598]) box(ctx, x, 707, 12, 45, 2, "#76614b", "#554333", 2);
  line(ctx, [[541, 719], [555, 702], [605, 702], [616, 719]], 7, "#b6996b");
  line(ctx, [[545, 716], [558, 704], [602, 704], [612, 715]], 1.5, "#e1c48f");
}
function mapStatic(ctx, world) {
  const random = rng();
  const grass = ctx.createLinearGradient(0, 0, WIDTH, HEIGHT);
  grass.addColorStop(0, "#455744"); grass.addColorStop(.5, "#566348"); grass.addColorStop(1, "#405542");
  ctx.fillStyle = grass; ctx.fillRect(0, 0, WIDTH, HEIGHT);
  for (let i = 0; i < 3400; i++) {
    const x = random() * WIDTH, y = random() * HEIGHT;
    ellipse(ctx, x, y, random() * 4 + .7, random() * 2 + .4,
      randomColor(random, ["#d9db9950", "#34463463", "#83926c60", "#bbb68745"]));
  }
  const edges = [[0, 0, WIDTH, 73, 49], [0, 735, WIDTH, 65, 43], [0, 65, 77, 685, 43], [1080, 65, 76, 685, 43]];
  for (const [x, y, w, h, count] of edges) {
    for (let i = 0; i < count; i++) {
      const tx = x + random() * w, ty = y + random() * h;
      if (ty > 654 && Math.abs(tx - 578) < 78) continue;
      tree(ctx, tx, ty, 11 + random() * 24, random);
    }
  }
  for (const [x, y, size] of [[468,167,29],[495,223,19],[672,226,27],[699,149,32],[596,288,21],
    [446,533,25],[502,596,29],[666,633,28],[706,521,21],[497,489,23],[112,414,17],[1047,428,23]]) {
    tree(ctx, x, y, size, random);
  }
  for (const [start, end, bends] of world.paths) {
    const a = world.places[start], b = world.places[end], points = [[a.x, a.y], ...bends, [b.x, b.y]];
    line(ctx, points, 62, "#374634");
    line(ctx, points, 54, "#92805d");
    line(ctx, points, 43, "#ba9d72");
    line(ctx, points, 33, "#bea37b");
  }
  for (let i = 0; i < 270; i++) {
    const x = 250 + random() * 661, y = 375 + random() * 48;
    ellipse(ctx, x, y, 1 + random() * 2, .8, "#66574066");
  }
  ellipse(ctx, 578, 399, 58, 46, "#58614b", "#3b4938", 4);
  ellipse(ctx, 578, 399, 48, 36, "#a29170", "#756e55", 2);
  ellipse(ctx, 578, 399, 33, 25, "#8b8d6d", "#c3b998", 2);
  for (let i = 0; i < 12; i++) {
    const angle = TAU * i / 12;
    ellipse(ctx, 578 + 50 * Math.cos(angle), 399 + 39 * Math.sin(angle), 7, 5, "#929784", "#576150", 1);
  }
  for (const key of ["home", "library", "workshop"]) building(ctx, world.places[key], key, random);
  garden(ctx, world.places.garden, random);
  furniture(ctx);
  gate(ctx);
  const vignette = ctx.createRadialGradient(578, 410, 170, 578, 410, 700);
  vignette.addColorStop(0, "#101c1600"); vignette.addColorStop(1, "#101c1665");
  ctx.fillStyle = vignette; ctx.fillRect(0, 0, WIDTH, HEIGHT);
  box(ctx, 25, 22, 1106, 756, 12, null, "#eee2b943");
  for (const [x, y, signX, signY] of [[25,22,1,1],[1131,22,-1,1],[25,778,1,-1],[1131,778,-1,-1]]) {
    line(ctx, [[x + 29 * signX, y], [x + 7 * signX, y], [x, y + 7 * signY], [x, y + 29 * signY]], 2, "#dfd2a583");
  }
}
const titles = {
  home: [253, 119, "HOME"], library: [898, 109, "LIBRARY"], garden: [259, 474, "GARDEN"],
  workshop: [900, 481, "WORKSHOP"], crossroads: [578, 462, "COMMONS"], arrival: [578, 765, "ARRIVAL"],
};

function locationLabel(ctx, place, key, selected) {
  const [x, y, detail] = titles[key];
  ctx.font = "600 17px Georgia";
  const w = Math.max(100, ctx.measureText(place.name).width + 22);
  box(ctx, x - w / 2, y - 14, w, 28, 6, "#222e25", selected ? "#ffdb96" : "#7b8868", selected ? 2 : 1);
  label(ctx, place.name, x, y, "#f2e9ca", "600 17px Georgia");
  if (key !== "arrival") {
    box(ctx, x - 38, y + 14, 76, 15, 4, "#263228");
    label(ctx, detail, x, y + 22, "#dcdfc1", '700 9px "Segoe UI"');
  }
}
function actor(ctx, point, name, visitor, icon, moving, offset = 0, above = false) {
  const [realX, y] = point, x = realX + offset;
  const tone = visitor ? "#a5e3ef" : "#ffdb97";
  if (offset) {
    line(ctx, [[realX, y], [x, y]], 2, tone);
    ellipse(ctx, realX, y, 3, 3, tone, "#26362a");
  }
  ellipse(ctx, x + 2, y + 5, 19, 13, "#222923ae");
  if (moving) ellipse(ctx, x, y, 21, 15, "#d6c08b27", "#efddaa9a", 1);
  ellipse(ctx, x, y, 13, 13, visitor ? "#345457" : "#725338", tone, 2);
  box(ctx, x - 5.8, y - .5, 11.6, 7, 3.5, tone);
  ellipse(ctx, x, y - 4, 4, 4, tone);
  ctx.font = '700 13px "Segoe UI"';
  const w = ctx.measureText(name).width + 18;
  const labelY = y + (above ? -44 : 17);
  box(ctx, x - w / 2, labelY, w, 23, 5, "#223027", tone, 1);
  label(ctx, name, x, labelY + 11, "#f3f2dc", '700 13px "Segoe UI"');
  if (icon) {
    ellipse(ctx, x + 20, y - 14, 10, 10, "#27362b", tone);
    label(ctx, icon, x + 20, y - 14, tone, '700 13px "Segoe UI"');
  }
}
function position(place, activity, tick) {
  if (activity.kind !== "moving" || !activity.path || tick >= activity.until) return [place.x, place.y];
  const segments = activity.path.slice(1).map((p, i) => Math.hypot(p[0] - activity.path[i][0], p[1] - activity.path[i][1]));
  let distance = segments.reduce((a, b) => a + b, 0) * Math.max(0, (tick - activity.start) / (activity.until - activity.start));
  for (const [i, length] of segments.entries()) {
    if (length && distance <= length) {
      const [a, b] = activity.path.slice(i, i + 2);
      return [a[0] + (b[0] - a[0]) * distance / length, a[1] + (b[1] - a[1]) * distance / length];
    }
    distance -= length;
  }
  return [place.x, place.y];
}

export function worldRenderer(canvas, world, select) {
  const ctx = canvas.getContext("2d");
  const scenic = document.createElement("canvas");
  scenic.width = WIDTH; scenic.height = HEIGHT;
  mapStatic(scenic.getContext("2d"), world);
  let state, received, follow, selected, positionCache = [0, 0], transform = [1, 0, 0];
  canvas.addEventListener("click", event => {
    const rect = canvas.getBoundingClientRect();
    const [z, ox, oy] = transform;
    const x = ((event.clientX - rect.left) * WIDTH / rect.width - ox) / z;
    const y = ((event.clientY - rect.top) * HEIGHT / rect.height - oy) / z;
    const object = Object.entries(world.objects).find(([, item]) => Math.hypot(item.xy[0] - x, item.xy[1] - y) < 24);
    if (object) { select("object", object[0]); return; }
    const place = Object.entries(world.places).find(([key, room]) => {
      const [l, t, r, b] = room.bounds, [tx, ty] = titles[key];
      return (x >= l && x <= r && y >= t && y <= b) || (Math.abs(tx-x) < 62 && Math.abs(ty-y) < 26);
    });
    if (place) select("place", place[0]);
  });

  function draw(now) {
    const {activity, status} = state ?? {activity: {}, status: {}};
    const tick = state ? state.tick + (status.paused || status.stopping || reduced.matches ? 0 : (now - received) / 1000) : 0;
    const resident = state ? position(world.places[state.place], activity, tick) : [255, 240];
    const z = follow ? 1.55 : 1;
    const goal = [Math.min(0, Math.max(WIDTH - WIDTH * z, WIDTH / 2 - resident[0] * z)),
      Math.min(0, Math.max(HEIGHT - HEIGHT * z, HEIGHT / 2 - resident[1] * z))];
    positionCache = positionCache.map((p, i) => p + (goal[i] - p) * (reduced.matches ? 1 : .13));
    transform = [z, ...positionCache];
    ctx.setTransform(z, 0, 0, z, ...positionCache);
    ctx.drawImage(scenic, 0, 0);
    for (const [key, item] of Object.entries(world.objects)) {
      const [x, y] = item.xy, chosen = selected === key;
      ellipse(ctx, x, y, 11, 11, chosen ? "#615133" : "#25362bdc",
        chosen ? "#ffeeac" : "#e6d7a6a0", chosen ? 2.4 : 1);
      label(ctx, mapIcons[key], x, y - .4, "#faf0cf", '700 13px "Segoe UI Symbol"');
    }
    for (const [key, place] of Object.entries(world.places)) locationLabel(ctx, place, key, key === selected);
    const visitor = state?.visitor.active ? [state.visitor.x, state.visitor.y] : null;
    const separation = visitor && state.identity && Math.hypot(visitor[0] - resident[0], visitor[1] - resident[1]) < 45
      ? (visitor[0] >= resident[0] ? 18 : -18) : 0;
    if (state?.identity) {
      const walking = activity.kind === "moving" && tick < activity.until;
      const icon = status.paused ? "Ⅱ" : status.phase === "thinking" ? "…" :
        status.phase === "unavailable" || status.phase === "error" ? "!" : activityIcons[activity.kind];
      const name = state.identity.name;
      actor(ctx, resident, name.length > 28 ? name.slice(0, 27) + "…" : name,
        false, icon, walking, -separation, Boolean(separation));
    }
    if (visitor) actor(ctx, visitor, state.visitor.name, true, "", false, separation);
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
  return {state(value) { state = value; received = performance.now(); },
    visitor(value) { if (state) state.visitor = value; },
    follow(value) { follow = value; }, select(value) { selected = value; }};
}
