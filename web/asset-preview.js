import {assetManifest, drawAsset} from "/art.js";

const groups = new Map();
const panel = document.getElementById("families");

for (const asset of assetManifest) {
  if (!groups.has(asset.category)) {
    const section = document.createElement("section");
    const heading = document.createElement("h2");
    heading.textContent = asset.category;
    const grid = document.createElement("div");
    grid.className = "family-grid";
    section.append(heading, grid);
    panel.append(section);
    groups.set(asset.category, grid);
  }

  const figure = document.createElement("figure");
  const canvas = document.createElement("canvas");
  canvas.width = 360; canvas.height = 120;
  canvas.setAttribute("aria-label", asset.id + " variants");
  const ctx = canvas.getContext("2d");
  const spread = canvas.width / asset.variants;

  for (let i = 0; i < asset.variants; i++) {
    ctx.fillStyle = i % 2 ? "#6c835a" : "#718962";
    ctx.fillRect(i * spread, 0, spread, canvas.height);
    const state = asset.states[i % asset.states.length] ?? "rest";
    drawAsset(ctx, asset.id, (i + .5) * spread, 87, {variant: i, state, time: 1.35 + i * .32,
      scale: asset.category === "Trees" ? 1 : 1.3});
  }

  const caption = document.createElement("figcaption");
  caption.textContent = asset.id.replaceAll("-", " ");
  if (asset.states.length) {
    const notes = document.createElement("small");
    notes.textContent = asset.states.join(" · ");
    caption.append(notes);
  }
  figure.append(canvas, caption);
  groups.get(asset.category).append(figure);
}
