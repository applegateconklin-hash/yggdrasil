"""Generate a dependency-free Ginnungagap presentation/debug artifact."""
from __future__ import annotations

from html import escape
from pathlib import Path


def render(world: dict, presentation: dict, destination: Path):
    places = world["places"]
    objects = world["objects"]
    xs = [place["x"] for place in places.values()]
    ys = [place["y"] for place in places.values()]
    width, height, margin = 1040, 680, 48
    x0, x1 = min(xs) - 120, max(xs) + 120
    y0, y1 = min(ys) - 120, max(ys) + 120

    def project(point):
        x, y = point
        px = margin + (x - x0) / max(1, x1 - x0) * (width - 2 * margin)
        py = margin + (y - y0) / max(1, y1 - y0) * (height - 2 * margin)
        return px, py

    svg = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(world["type"])} world map">']
    for path in world["paths"]:
        start, finish, bends = path
        points = [project((places[start]["x"], places[start]["y"])),
                  *(project(point) for point in bends),
                  project((places[finish]["x"], places[finish]["y"]))]
        svg.append('<polyline class="path" points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in points) + '"/>')
    resident = presentation["resident"]
    rx, ry = project(resident["position"])
    for key, place in places.items():
        x, y = project((place["x"], place["y"]))
        current = ' current' if key == resident["place"] else ''
        svg.append(f'<circle class="place{current}" cx="{x:.1f}" cy="{y:.1f}" r="11"/>')
        svg.append(f'<text x="{x + 14:.1f}" y="{y + 5:.1f}">{escape(place["name"])}</text>')
    svg.append(f'<circle class="resident" cx="{rx:.1f}" cy="{ry:.1f}" r="6"/><text class="resident-label" x="{rx + 11:.1f}" y="{ry - 8:.1f}">resident</text>')
    svg.append("</svg>")

    items = "".join(f'<li><b>{escape(obj["name"])}</b> · {escape(obj["place"])} — {escape(obj["description"])}</li>'
                    for obj in objects.values())
    computer = presentation["computer"]
    state = computer["state"]
    files = state.get("files", [])
    file_list = "".join(f"<li>{escape(item['path'])} · {item['bytes']} bytes</li>" for item in files) or "<li>No open project files.</li>"
    html = f'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ginnungagap debug viewer</title>
<style>
:root{{color-scheme:light dark;font:15px/1.45 system-ui,sans-serif}}*{{box-sizing:border-box}}body{{width:calc(100% - 2rem);max-width:1180px;margin:2rem auto;padding:0;overflow-wrap:anywhere}}h1{{margin-bottom:.2rem}}.sub{{opacity:.72;margin-top:0}}.grid{{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:1rem}}section{{min-width:0;border:1px solid #8886;border-radius:12px;padding:1rem;background:#8881}}svg{{display:block;width:100%;max-width:100%;height:auto;background:#71828b1f;border-radius:8px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}.path{{fill:none;stroke:#71828b;stroke-width:3;stroke-dasharray:8 7}}.place{{fill:#b5c9d2;stroke:#42616e;stroke-width:3}}.place.current{{fill:#f5be69}}.resident{{fill:#d52c4a;stroke:white;stroke-width:2}}text{{font-size:15px;fill:currentColor}}.resident-label{{font-weight:700}}dt{{font-weight:700;margin-top:.5rem}}dd{{margin-left:0}}li{{margin:.3rem 0}}@media(max-width:760px){{.grid{{grid-template-columns:minmax(0,1fr)}}}}
</style>
<h1>Ginnungagap — {escape(world['preset'])}</h1><p class="sub">WorldDefinitionV1 · seed {world['seed']} · isolated synthetic debug view</p>
<div class="grid"><section><h2>World and resident position</h2>{''.join(svg)}</section>
<section><h2>Runtime and current work</h2><dl>
<dt>Place</dt><dd>{escape(places[resident['place']]['name'])}</dd>
<dt>Position</dt><dd>{resident['position'][0]}, {resident['position'][1]}</dd>
<dt>Activity</dt><dd>{escape(resident['activity']['kind'])}: {escape(resident['activity']['label'])}</dd>
<dt>Runtime</dt><dd>{'available' if computer['execution_enabled'] else 'disabled or unavailable'} · {escape(computer['environment_id'])}</dd>
<dt>Current project</dt><dd>{escape(str(state.get('active_project_id') or 'none'))}</dd>
<dt>Execution state</dt><dd>{escape(str((state.get('execution') or {}).get('state', 'none')))}</dd>
<dt>Pending input</dt><dd>{escape(str(state.get('pending_input_prompt') or 'none'))}</dd>
<dt>Pending correspondence</dt><dd>{presentation['pending_correspondence']}</dd></dl>
<h3>Project files</h3><ul>{file_list}</ul></section>
<section><h2>Initial room objects</h2><ul>{items}</ul></section>
<section><h2>Capabilities</h2><pre>{escape(', '.join(f'{key}: {value}' for key, value in world['capabilities'].items()))}</pre>
<p>Player and resident project storage remain separate. This page contains only synthetic qualification data.</p></section></div>
</html>'''
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf-8")
    return destination
