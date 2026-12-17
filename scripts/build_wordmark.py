"""Build the outlined témoin wordmark (kit steps 1-6).

usage: python -I build_wordmark.py <Fraunces[SOFT,WONK,opsz,wght].ttf> <out_dir> <scratch_dir> [spacing]
spacing: "o" (default, keep Fraunces o's sidebearings) or "mock" (0.56 em box, 0.035 em each side).
"""

import json
import math
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

src, out_dir, scratch = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
spacing = sys.argv[4] if len(sys.argv) > 4 else "kit"
AXES = {"wght": 700, "opsz": 144, "SOFT": 0, "WONK": 0}

inst_path = scratch / "Fraunces-700-opsz144-SOFT0-WONK0.ttf"
font = instancer.instantiateVariableFont(TTFont(src), AXES)
font.save(inst_path)
font = TTFont(inst_path)
UPM = font["head"].unitsPerEm
LS = -0.01 * UPM  # letter-spacing -0.01 em, after every character (CSS behaviour)
gs = font.getGlyphSet()
order = font.getGlyphOrder()
hmtx = font["hmtx"]

hb_font = hb.Font(hb.Face(hb.Blob.from_file_path(str(inst_path))))


def shape(text):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf, {"kern": True, "liga": True})
    return [(order[i.codepoint], p.x_advance, p.x_offset, p.y_offset) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


def bounds(name):
    bp = BoundsPen(gs)
    gs[name].draw(bp)
    return bp.bounds  # xMin, yMin, xMax, yMax (font units, y up)


def contours(name):
    rp = DecomposingRecordingPen(gs)
    gs[name].draw(rp)
    out, cur = [], []
    for op, args in rp.value:
        cur.append((op, args))
        if op in ("closePath", "endPath"):
            out.append(cur)
            cur = []
    return out


def contour_bounds(c):
    pts = [p for _, args in c for p in args]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# --- measure Fraunces's own o and the i's dot
o_x0, o_y0, o_x1, o_y1 = bounds("o")
o_adv = hmtx["o"][0]
o_lsb, o_rsb = o_x0, o_adv - o_x1
o_h = o_y1 - o_y0
i_conts = sorted(contours("i"), key=lambda c: contour_bounds(c)[1])
dot_b = contour_bounds(i_conts[-1])  # the highest contour is the tittle
i_dot_cy = (dot_b[1] + dot_b[3]) / 2

# --- seal scale: disc (diameter 96 seal units) = height of the o, overshoot included
if spacing == "o":
    k = o_h / 96.0  # font units per seal unit
    disc_cy = (o_y0 + o_y1) / 2  # font units, y up
elif spacing == "mock":  # mockup exactly: svg 0.70 em tall on the baseline, seal unit 0.0056 em
    k = 0.0056 * UPM
    disc_cy = (0.0028 * UPM) + 50 * k
else:  # "kit": mockup scale (disc 0.5376 em, box 0.56 em) sitting on the o's overshoot line
    k = 0.0056 * UPM
    disc_cy = o_y0 + 48 * k
dot_v = 50 - (i_dot_cy - disc_cy) / k  # seal units, y down: dot centre level with the i's dot

# --- lay out: "tém" + seal-o + "in"
paths = []  # (svg path d)
pen = 0.0
glyph_log = []


def place(text):
    global pen
    for name, adv, xo, yo in shape(text):
        sp = SVGPathPen(gs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
        tp = TransformPen(sp, (1, 0, 0, -1, pen + xo, -yo))
        gs[name].draw(tp)
        paths.append(sp.getCommands())
        b = bounds(name)
        glyph_log.append({"glyph": name, "x": round(pen + xo, 2), "adv": adv, "kern_vs_hmtx": adv - hmtx[name][0]})
        bbox.append((b[0] + pen + xo, -(b[3] + yo), b[2] + pen + xo, -(b[1] + yo)))
        pen += adv + LS


bbox = []
place("tém")
if spacing == "o":
    disc_left = pen + o_lsb
    seal_adv = o_lsb + 96 * k + o_rsb
else:  # mockup: margin 0.035 em, box 0.56 em, seal unit 0.0056 em, box x 0..100 -> disc from 2
    disc_left = pen + 0.035 * UPM + 2 * k
    seal_adv = (0.035 * 2 + 0.56) * UPM
disc_cx = disc_left + 48 * k
seal_pen = pen
pen += seal_adv  # the seal is not text: no letter-spacing after it (as in the mockup)
place("in")


def X(u):
    return disc_cx + (u - 50) * k


def Y(v):  # svg y (down)
    return -disc_cy + (v - 50) * k


def fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def rect_disc(x0, x1, y0, y1, cx=50.0, cy=50.0, r=48.0):
    """Outline of rect [x0,x1]x[y0,y1] intersected with the disc, as an SVG path in wordmark units."""
    pts = []
    eps = 1e-9
    for x, ex in ((x0, "L"), (x1, "R")):
        for y, ey in ((y0, "T"), (y1, "B")):
            if math.hypot(x - cx, y - cy) < r - eps:
                pts.append((x, y, {ex, ey}))
    for y, e in ((y0, "T"), (y1, "B")):
        if abs(y - cy) < r:
            hw = math.sqrt(r * r - (y - cy) ** 2)
            for x in (cx - hw, cx + hw):
                if x0 < x < x1:
                    pts.append((x, y, {e, "C"}))
    for x, e in ((x0, "L"), (x1, "R")):
        if abs(x - cx) < r:
            hh = math.sqrt(r * r - (x - cx) ** 2)
            for y in (cy - hh, cy + hh):
                if y0 < y < y1:
                    pts.append((x, y, {e, "C"}))
    if not pts:
        return None
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    pts.sort(key=lambda p: math.atan2(p[1] - my, p[0] - mx))
    R = fmt(r * k)
    d = f"M{fmt(X(pts[0][0]))} {fmt(Y(pts[0][1]))}"
    for i in range(len(pts)):
        p, q = pts[i], pts[(i + 1) % len(pts)]
        if (p[2] & q[2]) - {"C"}:
            d += f"L{fmt(X(q[0]))} {fmt(Y(q[1]))}"
        else:
            a = (math.atan2(q[1] - cy, q[0] - cx) - math.atan2(p[1] - cy, p[0] - cx)) % (2 * math.pi)
            d += f"A{R} {R} 0 {1 if a > math.pi else 0} 1 {fmt(X(q[0]))} {fmt(Y(q[1]))}"
    return d + "Z"


def seal_shapes(stripe_ys, stripe_h):
    ds = []
    for y in stripe_ys:
        for x0, x1 in ((0, 57), (69, 100)):
            d = rect_disc(x0, x1, y, y + stripe_h)
            if d:
                ds.append(d)
    line = (X(61.5), Y(dot_v), X(64.5) - X(61.5), Y(98) - Y(dot_v))
    dot = (X(63), Y(dot_v), 7 * k)
    return ds, line, dot


stripes9, line, dot = seal_shapes([4 + 11 * i for i in range(9)], 6)

# ink bounds (svg coords)
bbox.append((X(2), Y(2), X(98), Y(98)))
bbox.append((dot[0] - dot[2], dot[1] - dot[2], dot[0] + dot[2], dot[1] + dot[2]))
vx0 = math.floor(min(b[0] for b in bbox))
vy0 = math.floor(min(b[1] for b in bbox))
vx1 = math.ceil(max(b[2] for b in bbox))
vy1 = math.ceil(max(b[3] for b in bbox))


def svg(fill):
    body = "\n".join(f'    <path d="{d}"/>' for d in paths)
    seal = "".join(stripes9)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx0} {vy0} {vx1 - vx0} {vy1 - vy0}" role="img" aria-label="témoin">
  <title>témoin</title>
  <g fill="{fill}">
{body}
    <path d="{seal}"/>
    <rect x="{fmt(line[0])}" y="{fmt(line[1])}" width="{fmt(line[2])}" height="{fmt(line[3])}"/>
    <circle cx="{fmt(dot[0])}" cy="{fmt(dot[1])}" r="{fmt(dot[2])}"/>
  </g>
</svg>
"""


out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / "temoin-blue.svg").write_text(svg("#2435F4"))
(out_dir / "temoin-paper.svg").write_text(svg("#F5F4F2"))

report = {
    "upm": UPM,
    "spacing": spacing,
    "o_bounds_em": [round(v / UPM, 4) for v in (o_x0, o_y0, o_x1, o_y1)],
    "o_height_em": round(o_h / UPM, 4),
    "o_adv_em": round(o_adv / UPM, 4),
    "o_lsb_em": round(o_lsb / UPM, 4),
    "o_rsb_em": round(o_rsb / UPM, 4),
    "seal_unit_em": round(k / UPM, 6),
    "mock_seal_unit_em": 0.0056,
    "disc_sidebearing_mock_em": round(0.035 + 2 * 0.0056, 4),
    "seal_advance_em": round(seal_adv / UPM, 4),
    "mock_seal_advance_em": 0.63,
    "i_dot_bounds_em": [round(v / UPM, 4) for v in dot_b],
    "i_dot_centre_y_em": round(i_dot_cy / UPM, 4),
    "seal_dot_v": round(dot_v, 3),
    "kit_dot_v": -14,
    "seal_dot_centre_y_em": round(-dot[1] / UPM, 4),
    "i_dot_centre_x_em": round((dot_b[0] + dot_b[2]) / 2 / UPM, 4),
    "glyphs": glyph_log,
    "viewBox": [vx0, vy0, vx1 - vx0, vy1 - vy0],
    "width_over_fontsize": round((vx1 - vx0) / UPM, 3),
    "disc_left_x": round(X(2), 2),
    "seal_pen": round(seal_pen, 2),
}
(scratch / "wordmark-report.json").write_text(json.dumps(report, indent=1))
print(json.dumps({k_: v for k_, v in report.items() if k_ != "glyphs"}, indent=1))
for g in glyph_log:
    print(g)
