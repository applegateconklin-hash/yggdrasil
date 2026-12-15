// Original MIDGARD artwork. Coordinates are local to each sprite's ground anchor.
const PI = Math.PI;
const petalColors = ["#e8c97e", "#c6a6d6", "#e5a88f", "#eee4c6", "#9fbbd2"];
const evergreen = ["#284b40", "#3b6251", "#5d8060"];
const broadleaf = ["#344d37", "#53744c", "#78915c"];
const willow = ["#405b40", "#617f4d", "#a0a86a"];

function oval(g, x, y, rx, ry, paint, rotation = 0) {
  g.beginPath();
  g.ellipse(x, y, rx, ry, rotation, 0, 2 * PI);
  g.fillStyle = paint;
  g.fill();
}

function stroke(g, points, paint, width = 1) {
  g.beginPath();
  g.moveTo(...points[0]);
  for (const point of points.slice(1)) g.lineTo(...point);
  g.strokeStyle = paint;
  g.lineWidth = width;
  g.lineCap = "round";
  g.lineJoin = "round";
  g.stroke();
}

function shape(g, points, paint) {
  g.beginPath();
  g.moveTo(...points[0]);
  for (const point of points.slice(1)) g.lineTo(...point);
  g.closePath();
  g.fillStyle = paint;
  g.fill();
}

function shade(g, width, x = 2, y = 2) {
  oval(g, x, y, width, width * .34, "#2536274c");
}

function tuft(g, kind, variant) {
  const greens = ["#697d4d", "#8ba067", "#acb278"];
  if (kind === "leaf-litter" || kind === "moss") {
    for (let i = 0; i < 11; i++) {
      const p = i * 2.4 + variant;
      oval(g, Math.cos(p) * (5 + i * 1.2), Math.sin(p) * (2 + i * .6),
        kind === "moss" ? 5 : 3.2, 1.9, (kind === "moss" ? greens : ["#b69664", "#806342", "#a17750"])[i % 3], p);
    }
    return;
  }
  if (kind === "clover") {
    for (const [x, y] of [[-8, -4], [2, -9], [8, -2], [-1, 1]]) {
      stroke(g, [[x, y + 5], [x, y]], "#648350");
      for (let i = 0; i < 3; i++) {
        const theta = i * 2 * PI / 3;
        oval(g, x + Math.cos(theta) * 2, y + Math.sin(theta) * 2, 2.7, 2, "#95a877", theta);
      }
    }
    return;
  }
  for (let i = 0; i < 8; i++) {
    const x = (i - 3.5) * 2.9;
    const height = 4 + ((i * 7 + variant * 3) % 9) * .9;
    const bend = Math.sin(i * 4 + variant) * 3;
    stroke(g, [[x, 2 + i % 3], [x + bend * .4, -height * .43], [x + bend, -height]], greens[i % 3], 1.25);
  }
}

function flower(g, variant) {
  const tones = petalColors;
  for (let i = 0; i < 5; i++) {
    const x = (i - 2) * 5 + Math.sin(i * 7 + variant);
    const y = -(5 + (i * 7 + variant * 2) % 12);
    stroke(g, [[x * .65, 3], [x, y]], "#527345", 1.2);
    oval(g, x - 2, y + 4, 3, 1.2, "#77915a", .55);
    const petals = 4 + (variant + i) % 3;
    for (let p = 0; p < petals; p++) {
      const a = p * 2 * PI / petals;
      oval(g, x + Math.cos(a) * 2.3, y + Math.sin(a) * 2.3, 2.1, 1.6, tones[(variant + i) % tones.length], a);
    }
    oval(g, x, y, 1.3, 1.3, "#b58f4a");
  }
}

function fern(g, variant) {
  for (let n = -2; n <= 2; n++) {
    const tx = n * 10;
    const ty = -24 + Math.abs(n) * 4;
    const bend = n * 2 + (variant % 2 ? 2 : -2);
    const tip = [tx + bend, ty];
    stroke(g, [[0, 2], [tx * .56, ty * .64], tip], "#4f754f", 1.6);
    for (let i = 2; i <= 7; i++) {
      const t = i / 8;
      const x = tip[0] * t;
      const y = tip[1] * t;
      const size = (1 - t) * 7 + 1;
      for (const sign of [-1, 1]) {
        shape(g, [[x, y], [x + sign * size, y - 1], [x + sign * size * .75, y - 4], [x, y - 2]],
          (i + n + variant) % 2 ? "#80a46b" : "#639358");
      }
    }
  }
}

function mushroom(g, variant) {
  shade(g, 13);
  for (const [x, y, scale] of [[-7, 1, .64], [1, -5, 1], [10, 1, .5]]) {
    stroke(g, [[x, y + 5 * scale], [x + 1, y - 4 * scale]], "#e4d7ba", 3.5 * scale);
    oval(g, x, y - 3 * scale, 7 * scale, 2.3 * scale, "#b99877");
    g.beginPath();
    g.ellipse(x, y - 3 * scale, 7 * scale, 5 * scale, 0, PI, 2 * PI);
    g.fillStyle = ["#ba7458", "#aa8a64", "#c09d79"][variant % 3];
    g.fill();
    oval(g, x - 1, y - 6 * scale, 1.9 * scale, .9 * scale, "#e8c8a8");
  }
}

function tree(g, kind, variant) {
  const small = kind === "sapling";
  const pine = kind === "evergreen" || (small && variant % 2);
  const birch = kind === "birch";
  const damp = kind === "willow";
  const colors = pine ? evergreen : damp ? willow : broadleaf;
  if (small) g.scale(.58, .62);
  shade(g, 35, 12, 7);
  const trunk = birch ? "#d1c5a5" : "#84634c";
  shape(g, [[-6, 4], [-3, -11], [-4, -38], [2, -43], [7, -5], [9, 3]], trunk);
  if (birch) {
    stroke(g, [[-3, -3], [2, -4]], "#665c50", 1.7);
    stroke(g, [[1, -13], [5, -14]], "#665c50", 1.6);
    stroke(g, [[-2, -23], [2, -24]], "#665c50", 1.25);
  }
  if (pine) {
    for (let i = 0; i < 3; i++) {
      const y = -12 - i * 14;
      const w = 32 - i * 6;
      shape(g, [[-w, y], [-17, y - 12], [-3, y - 34 + variant % 3], [w, y - 3], [13, y + 4]],
        colors[i < 2 ? 0 : 1]);
      shape(g, [[-w + 5, y - 1], [-4, y - 28], [1, y - 12], [-10, y + 1]], colors[i === 0 ? 1 : 2]);
      stroke(g, [[5, y - 8], [w - 10, y - 2]], "#74927680", 1.8);
    }
    return;
  }
  for (const [x, y, rx, ry, layer] of [[-16,-37,22,19,0],[16,-36,22,19,0],[0,-26,29,21,0],
    [2,-49,24,17,1],[-18,-45,17,16,1],[13,-41,22,16,1],[-8,-55,15,12,2],[14,-46,12,10,2]]) {
    oval(g, x + Math.sin(variant * 3 + x) * 4, y, rx, birch ? ry + 2 : ry, colors[layer]);
  }
  for (let i = 0; i < 15; i++) {
    const angle = i * 1.8 + variant;
    oval(g, Math.cos(angle) * 23, -43 + Math.sin(angle) * 15, 2.7, 1.7, "#cad49565", angle);
    if (damp) stroke(g, [[Math.cos(angle) * 26, -38], [Math.cos(angle) * 31, -20 + i % 5]],
      colors[1 + i % 2], 1.2);
  }
}

function brush(g, variant) {
  shade(g, 21);
  for (const [x, y, r] of [[-11,-4,9],[11,-5,10],[0,-10,12],[-6,-11,8],[7,-12,7]]) {
    oval(g, x, y, r, r * .75, broadleaf[(variant + Math.round(Math.abs(x))) % 3]);
    oval(g, x - 2, y - 3, r * .45, r * .27, "#a3ad744c");
  }
  if (variant % 3 === 2) {
    for (const [x, y] of [[-11,-8],[-3,-13],[8,-10],[10,-6]]) oval(g,x,y,1.35,1.4,"#c38a70");
  }
}

function reeds(g, kind, variant) {
  if (kind === "lily") {
    for (const [x,y] of [[-9,3],[7,-6],[12,7]]) {
      oval(g, x, y + 2, 9, 4, "#34595875");
      oval(g, x, y, 7, 4, "#698d64", .18);
      shape(g, [[x,y],[x+7,y-1],[x+6,y+3]], "#719891");
      stroke(g, [[x,y],[x-5,y-1]], "#b5bd7e", .55);
    }
    if (variant % 2 === 0) {
      for (let i = 0; i < 6; i++) oval(g, 7 + Math.cos(i)*2, -6 + Math.sin(i)*2, 2, 1.5, "#e1b9c0", i);
      oval(g, 7, -6, 1, 1, "#e7cd89");
    }
    return;
  }
  for (let i = 0; i < 7; i++) {
    const x = i * 4 - 12;
    const y = -14 - ((i * 7 + variant) % 18);
    const target = x + (i - 3) * 1.2;
    stroke(g, [[x * .74, 4], [x, -7], [target, y]], i % 2 ? "#9ca267" : "#5d8057", 1.4);
    shape(g, [[x,-6], [x + 7,-17 - i % 3], [x + 2,-6]], "#6f925d");
    if (kind === "cattail" && i % 2 === 1) oval(g, target, y + 1, 2, 5.4, "#895c43", (i - 3) * -.09);
  }
}

function furnishing(g, kind, variant) {
  shade(g, kind === "stone" ? 24 : 19);
  if (kind === "birdhouse") {
    stroke(g, [[1,2],[1,-19]], "#70543a", 4);
    shape(g, [[-10,-12],[-10,-28],[10,-28],[10,-12]], "#ad8256");
    shape(g, [[-14,-25],[0,-40],[14,-25],[10,-23],[0,-32],[-10,-23]], "#675949");
    oval(g,1,-24,3,3.5,"#342e25");
    stroke(g, [[1,-19],[6,-17]], "#dec08a", 2);
    return;
  }
  if (kind === "note") {
    shape(g, [[-12,-6],[8,-11],[13,-1],[-6,4]], "#f0dcaa");
    stroke(g, [[-7,-5],[5,-8]], "#a68e62");
    stroke(g, [[-5,-2],[6,-5]], "#aa936d");
    return;
  }
  if (kind === "gift") {
    shape(g, [[-13,-11],[12,-11],[13,2],[-11,4]], "#a78359");
    shape(g, [[-13,-11],[-7,-17],[16,-17],[12,-11]], "#d2ac75");
    stroke(g, [[1,-17],[0,-11],[1,3]], "#ebcf86", 2.5);
    return;
  }
  if (kind === "stone" || kind === "pebbles") {
    const minerals = [
      ["#838979", "#99a08c", "#757a76"], ["#788481", "#97a8a0", "#69716f"],
      ["#908375", "#b0a298", "#796d66"],
    ][variant % 3];
    if (kind === "pebbles") {
      for (let i = 0; i < 8; i++) {
        const a = i * 2.9 + variant;
        oval(g, Math.cos(a) * (6 + i), Math.sin(a) * 7, 2 + i % 3, 1.3 + i % 2, minerals[i % 3], a);
      }
    } else {
      shape(g, [[-23,1],[-20,-12],[-10,-20],[7,-21],[17,-14],[24,-3],[19,5],[0,7]], minerals[0]);
      shape(g, [[-20,-12],[-10,-20],[7,-21],[15,-14],[6,-9],[-11,-8]], minerals[1]);
      shape(g, [[-17,-6],[-10,-8],[1,-9],[4,-6],[-6,-2],[-17,-1]], "#74906a");
      stroke(g, [[12,-13],[8,-8],[12,-4],[14,2]], "#66695f", .95);
    }
    return;
  }
  if (kind === "branch") {
    if (variant === 1) g.rotate(.26);
    if (variant === 2) g.scale(-1,.82);
    stroke(g, [[-16,7],[-3,2],[7,-4],[15,-9]], "#6c523b", 4);
    stroke(g, [[-3,2],[-6,-4],[-13,-7]], "#826747", 2.2);
    stroke(g, [[6,-4],[15,-3],[20,-5]], "#76593e", 2.7);
    return;
  }
  if (kind === "log" || kind === "stump") {
    const bark = ["#776044", "#695747", "#87694d"][variant % 3];
    const length = kind === "log" ? 29 : 0;
    shape(g, [[-14,2],[-14,-16],[length - 8,-21],[length+3,-12],[length-1,0],[-3,7]], bark);
    oval(g, -7, -6, 9, 12, "#b59161", .25);
    oval(g, -7, -6, 5.5, 8, "#9f7a56", .25);
    oval(g, -6, -6, 2.6, 4.3, "#c19d71", .25);
    if (length) stroke(g, [[1,-13],[12,-14],[length - 4,-18]], "#a4865b", 1.8);
    return;
  }
  if (kind === "bridge") {
    shape(g, [[-25,-13],[25,-13],[25,8],[-25,8]], variant ? "#7f715d" : "#a17d52");
    for (let x = -24; x <= 24; x += 6) stroke(g, [[x,-13],[x,8]], "#684d37");
    stroke(g, [[-25,-14],[25,-14]], "#cfad77", 3);
    stroke(g, [[-25,9],[25,9]], "#684f39", 3);
    return;
  }
  if (kind === "bench" || kind === "fence") {
    for (const x of [-17,17]) stroke(g, [[x,4],[x,-18]], "#71543d", 4);
    stroke(g, [[-20,-13],[20,-13]], variant ? "#8c795c" : "#a78058", 5);
    stroke(g, [[-20,-6],[20,-6]], "#8c6949", 4);
    if (kind === "bench") shape(g, [[-19,-4],[19,-4],[22,3],[-22,3]], "#ba9465");
    return;
  }
  shape(g, [[-17,-9],[14,-9],[19,6],[-20,6]], variant ? "#957450" : "#b3865c");
  shape(g, [[-14,-7],[12,-7],[15,3],[-16,3]], "#5b5140");
  for (const [x,y] of [[-10,-4],[-4,1],[5,-4],[10,0]]) {
    oval(g, x, y, 3.6, 2, "#8cad6f", x * .15);
    oval(g, x + 1, y - 1, 1.1, 1.4, "#d7b47c");
  }
}

function animal(g, kind, variant, state, time) {
  const walking = ["walk", "run", "forage", "following", "hop", "climb"].includes(state);
  const flying = state === "fly";
  const phase = time * (state === "run" ? 14 : 9);
  const step = walking ? Math.sin(phase) : 0;
  const restless = flying ? Math.sin(phase * 1.8) : step;
  const raise = flying ? 9 : state === "hop" ? Math.abs(step) * 5 : 0;
  const tones = ["#b47453", "#9c7660", "#c58a60"];
  shade(g, kind === "cat" ? 20 : 12);
  g.translate(0, -raise);
  if (state === "forage") g.rotate(Math.sin(phase * .7) * .12);
  if (state === "climb") g.rotate(-.42);
  if (state === "hide") { g.scale(.83, .70); g.globalAlpha *= .84; }
  if (kind === "butterfly") {
    const spread = flying ? 3 + Math.abs(restless) * 9 : 9;
    oval(g,-spread*.63,-10,spread,7,petalColors[variant % 5],.55);
    oval(g,spread*.63,-10,spread,7,petalColors[(variant + 1) % 5],-.55);
    oval(g,-spread*.55,-5,spread*.65,4,"#ca907a",.3);
    oval(g,spread*.55,-5,spread*.65,4,"#dca67f",-.3);
    stroke(g, [[0,-14],[0,-3]], "#4a4135", 1.5);
    stroke(g, [[-3,-17],[0,-14],[3,-17]], "#514834", .7);
    return;
  }
  if (kind === "frog") {
    oval(g,-7,-3,6,4,"#617e4e",-.55);
    oval(g,7,-3,6,4,"#617e4e",.55);
    oval(g,0,-7,9,7,"#88a365");
    for (const x of [-5, 5]) {
      oval(g,x,-12,3.2,3.3,"#9db979");
      oval(g,x,-12,1.05,1.45,"#293b32");
    }
    stroke(g, [[-5,-5],[0,-4],[5,-5]], "#637d55", .85);
    return;
  }
  if (kind === "songbird") {
    if (state === "perch") {
      stroke(g, [[-10,1],[9,0]], "#785b42", 1.8);
      g.translate(0, -2);
    }
    oval(g,-3,-8,11,6.7,"#756e64",-.15);
    shape(g, [[-10,-8],[-18,-5],[-17,-2],[-5,-5]], "#5c6159");
    oval(g,3,-8,7,5.8,"#d0b39a",.08);
    oval(g,6,-13,5,4.8,["#667d72","#7b8066","#666f75"][variant%3]);
    oval(g,-6,-9 - (flying ? restless*5 : 0),7,3.4,"#687871",flying ? -.2 + restless*.68 : -.2);
    shape(g, [[10,-13],[15,-11],[10,-10]], "#c08f54");
    oval(g,8,-14,1.1,1.2,"#242e26");
    if (!flying) stroke(g, [[-3,-3],[-4 + step,0],[0 + step,0]], "#987a58", 1.2);
    return;
  }
  if (kind === "squirrel") {
    oval(g,-12,-11 - step*1.4,8.2,14,tones[variant%3],-.63);
    oval(g,-13,-17,4.7,8.1,"#d19c6c",-.67);
    oval(g,-1,-5,10,6.7,tones[variant%3]);
    oval(g,5,-5,6,4,"#d2ac87");
    oval(g,7,-10,6,5.8,tones[variant%3]);
    oval(g,5,-15,2.2,3.9,"#a87255",-.3);
    oval(g,10,-11,1.1,1.2,"#232f29");
    oval(g,13,-9,1.4,1.2,"#5a4438");
    stroke(g, [[-4,-2],[-2-step*3,1],[2-step*3,1]], "#7f5947", 1.7);
    return;
  }
  if (kind === "mouse") {
    stroke(g, [[-8,-5],[-14,-2],[-20,-1],[-24,-4-step*2]], "#b18e84", 1.45);
    oval(g,-3,-5,10,6.2,"#93817a");
    oval(g,6,-5,6.5,4.7,"#ac9891");
    oval(g,3,-9,3.7,4.1,"#b98f89");
    oval(g,3,-9,2.2,2.7,"#d4aaa1");
    oval(g,9,-6,1,1.05,"#2b302a");
    oval(g,13,-5,1.6,1.05,"#ba8d88");
    return;
  }
  const fur = ["#8c796a", "#af8d69", "#686b61"][variant%3];
  const curled = ["rest", "hide"].includes(state);
  stroke(g, [[-10,-6],[-20,-4],[-22,-13 + step]], fur, 5);
  oval(g,-3,-7,13,curled ? 8 : 5.7,fur);
  for (const [x, movement] of [[-9,step],[5,-step]]) {
    oval(g,x + movement*3,-2,3.7,2.5,fur);
    oval(g,x + movement*3,0,3.2,1.65,"#d1b38f");
  }
  oval(g,10,curled ? -5 : -11,7,6,fur);
  const height = curled ? -6 : -13;
  for (const x of [7,14]) shape(g, [[x-3,height],[x,height-6],[x+3,height]], fur);
  oval(g,12,curled ? -5 : -10,1,.9,"#e7c887");
  oval(g,16,curled ? -4 : -9,1.3,1,"#514339");
}

const families = [
  ["grass", "Ground", 5], ["clover", "Ground", 3], ["moss", "Ground", 3],
  ["leaf-litter", "Ground", 3], ["wildflower", "Flora", 5], ["fern", "Flora", 3],
  ["mushroom", "Flora", 3], ["shrub", "Flora", 3], ["sapling", "Trees", 4],
  ["deciduous", "Trees", 4], ["evergreen", "Trees", 4], ["birch", "Trees", 4],
  ["willow", "Trees", 4], ["reeds", "Water", 3], ["cattail", "Water", 3], ["lily", "Water", 3],
  ["stone", "Objects", 3], ["pebbles", "Objects", 3], ["log", "Objects", 3],
  ["stump", "Objects", 3], ["branch", "Objects", 3], ["bridge", "Objects", 2],
  ["bench", "Objects", 2], ["birdhouse", "Objects", 1],
  ["note", "Objects", 1], ["gift", "Objects", 1], ["fence", "Objects", 2], ["garden-bed", "Objects", 2],
  ["squirrel", "Wildlife", 3, ["forage", "walk", "run", "climb", "rest"]],
  ["songbird", "Wildlife", 3, ["fly", "perch", "forage", "rest"]],
  ["mouse", "Wildlife", 3, ["walk", "run", "forage", "hide", "rest"]],
  ["butterfly", "Wildlife", 5, ["fly", "rest"]], ["frog", "Wildlife", 3, ["hop", "rest"]],
  ["cat", "Companion", 3, ["walk", "following", "rest"]],
];

export const assetManifest = Object.freeze(families.map(([id, category, variants, states]) =>
  ({id, category, variants, states: states ?? [], source: "web/art.js",
    provenance: "Original YGGDRASIL artwork. Relicensing requires project owner approval."})));

const familyById = new Map(assetManifest.map(asset => [asset.id, asset]));

export function drawAsset(g, id, x, y, options = {}) {
  const {scale = 1, facing = 1, variant = 0, state = "rest", time = 0} = options;
  const family = familyById.get(id);
  if (!family) return;
  g.save();
  g.translate(x, y);
  g.scale(scale * facing, scale);
  if (family.states.length) animal(g, id, variant, state, time);
  else if (family.category === "Trees") tree(g, id, variant);
  else if (family.category === "Ground") tuft(g, id, variant);
  else if (family.category === "Water") reeds(g, id, variant);
  else if (family.category === "Objects") furnishing(g, id, variant);
  else if (id === "fern") fern(g, variant);
  else if (id === "mushroom") mushroom(g, variant);
  else if (id === "shrub") brush(g, variant);
  else flower(g, variant);
  g.restore();
}
