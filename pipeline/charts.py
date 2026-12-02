"""Inline SVG charts, rendered at build time. Colours come from CSS classes so light and dark mode both work;
every mark carries a data-tip that static/site.js shows on hover, and every chart has a table view on its page."""
import hashlib
import statistics as st
from html import escape


def _tip(*lines):
    return escape("\n".join(lines), quote=True)


def slope(c, own):
    """Their rank on the left, ours on the right, one line per humanizer."""
    tools = c["tools"]
    n, row, top = len(tools), 26, 34
    w, xl, xr = 600, 210, 390
    h = top + n * row + 6
    y = lambda rank: top + (rank - 1) * row + row / 2
    out = [f'<svg class="chart slope-chart" viewBox="0 0 {w} {h}" role="img" aria-label="Rank changes: their ranking on the left, ours on the right">',
           f'<text class="axt head" x="{xl}" y="16" text-anchor="end">Their rank</text>',
           f'<text class="axt head" x="{xr}" y="16">Our rank</text>']
    for t in sorted(tools, key=lambda t: t["slug"] == own):       # own line drawn last, on top
        cls = "sl own" if t["slug"] == own else "sl"
        y1, y2 = y(t["their_rank"]), y(t["our_rank"])
        move = "no change" if t["delta"] == 0 else (f"up {t['delta']}" if t["delta"] > 0 else f"down {-t['delta']}")
        tip = _tip(t["name"], f"Their #{t['their_rank']} ({t['their_composite']:.1f}) → our #{t['our_rank']} ({t['our_composite']:.1f}), {move}",
                   f"Judged meaning {t['judged_meaning'] * 100:.0f} vs their similarity {t['their_meaning'] * 100:.0f}")
        name = escape(t["name"])
        out.append(f'<g class="{cls}" data-tip="{tip}">'
                   f'<line class="hit" x1="{xl + 8}" y1="{y1}" x2="{xr - 8}" y2="{y2}"/>'
                   f'<line x1="{xl + 8}" y1="{y1}" x2="{xr - 8}" y2="{y2}"/>'
                   f'<circle cx="{xl + 8}" cy="{y1}" r="4"/><circle cx="{xr - 8}" cy="{y2}" r="4"/>'
                   f'<text x="{xl - 4}" y="{y1 + 4}" text-anchor="end">{name} <tspan class="dim">#{t["their_rank"]}</tspan></text>'
                   f'<text x="{xr + 4}" y="{y2 + 4}"><tspan class="dim">#{t["our_rank"]}</tspan> {name}</text></g>')
    out.append("</svg>")
    return "".join(out)


def x_lo(c):
    """Left edge of the scatter: the 1st percentile of their similarity, rounded down to 0.05, between 0.6 and 0.8.
    The few texts further left are drawn on the edge and counted in the caption."""
    sims = sorted(x["their_similarity"] for x in c["per_text"] if x["their_similarity"] is not None)
    return max(0.6, min(int(sims[len(sims) // 100] * 20) / 20, 0.8))


def scatter(c, names, link=""):
    """Every text: their embedding similarity (x) against the judges' mean meaning rating (y).
    link: path from the page to the cycle folder, so each dot links to its text."""
    rows = [x for x in c["rows"] if x["their_similarity"] is not None]
    w, h, ml, mr, mt, mb = 640, 330, 44, 14, 14, 42
    lo, hi = x_lo(c), 1.0
    px = lambda s: ml + (max(lo, min(hi, s)) - lo) / (hi - lo) * (w - ml - mr)
    py = lambda m: mt + (5 - m) / 4 * (h - mt - mb)
    out = [f'<svg class="chart scatter" viewBox="0 0 {w} {h}" role="img" aria-label="Each text: their similarity score against the judges\' meaning rating">',
           f'<rect class="zone" x="{ml}" y="{mt}" width="{px(0.85) - ml}" height="{h - mt - mb}"/>']
    for m in range(1, 6):
        out.append(f'<line class="grid" x1="{ml}" x2="{w - mr}" y1="{py(m)}" y2="{py(m)}"/><text class="axt" x="{ml - 8}" y="{py(m) + 4}" text-anchor="end">{m}</text>')
    for s in [v for v in (0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0) if v >= lo and (lo >= 0.7 or v * 100 % 10 == 0 or v == 0.85)]:
        out.append(f'<text class="axt" x="{px(s)}" y="{h - mb + 16}" text-anchor="middle">{s:g}</text>')
    out.append(f'<line class="cut" x1="{px(0.85)}" x2="{px(0.85)}" y1="{mt}" y2="{h - mb}"/>'
               f'<text class="axt zone-label" x="{ml + 6}" y="{mt + 14}">penalised by them for "meaning drift"</text>'
               f'<text class="axt" x="{(ml + w - mr) / 2}" y="{h - 6}" text-anchor="middle">Their similarity score (embedding)</text>')
    for x in rows:
        mean = st.mean(x["meaning"].values())
        j = int(hashlib.sha256(f'{x["tool"]}{x["sample_id"]}'.encode()).hexdigest()[:8], 16) / 2 ** 32 - 0.5
        jx = int(hashlib.sha256(f'x{x["tool"]}{x["sample_id"]}'.encode()).hexdigest()[:8], 16) / 2 ** 32 - 0.5
        tip = _tip(f'{names.get(x["id"], x["id"])} · {(x["category"] or "").replace("_", " ")}',
                   f'Their similarity {x["their_similarity"]:.3f}' + (" (left of the chart edge)" if x["their_similarity"] < lo else ""),
                   "Judges: " + " / ".join(str(v) for v in x["meaning"].values()) + f' · invented {st.mean(x["invented"].values()):.1f}')
        out.append(f'<a href="{link}{x["id"]}/#t-{x["sample_id"]}"><circle class="pt" cx="{px(x["their_similarity"]) + jx * 3:.1f}" '
                   f'cy="{py(mean) + j * 22:.1f}" r="3.5" data-tip="{tip}"/></a>')
    pts = []
    for b in range(int((hi - lo) / 0.025) + 1):                       # mean judged meaning per 0.025 band, where the band has enough texts
        a = lo + b * 0.025
        inside = [st.mean(x["meaning"].values()) for x in rows if a <= x["their_similarity"] < a + 0.025]
        if len(inside) >= 12:
            pts.append(f"{px(a + 0.0125):.1f},{py(st.mean(inside)):.1f}")
    if len(pts) > 1:
        out.append(f'<polyline class="trend" points="{" ".join(pts)}"/>')
    out.append("</svg>")
    return "".join(out)
