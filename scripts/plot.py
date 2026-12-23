"""Draw docs/img/leaky-group.svg from one simulated run with a leaking cell group.

    python3 scripts/plot.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packlab.runner import FAULTS, run  # noqa: E402

W, H, LEFT, RIGHT, TOP, BOTTOM = 820, 380, 60, 24, 100, 46
INK, DIM, GRID = "#191919", "#666666", "#e8e8e8"
HIGH, LOW = "#257de0", "#f47230"


def text(x, y, s, size=12, fill=INK, weight=400, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{s}</text>')


def main():
    report = run(fault="leaky_group", seed=0)
    rows = report.rows
    flagged_s = report.anomalies["cell_spread"][0]
    starts_s = FAULTS["leaky_group"].at_s
    end = rows[-1]["time_s"]
    lo, hi = 3.0, 4.3
    X = lambda t: LEFT + (W - LEFT - RIGHT) * t / end
    Y = lambda v: TOP + (H - TOP - BOTTOM) * (hi - v) / (hi - lo)

    out = [text(20, 28, "A leaking cell group, seen by the test bench", 18, weight=700),
           text(20, 48, f"Simulated 13S4P pack. One group starts losing 2 A at {starts_s} s. The runner "
                        f"flags the spread between cells at {flagged_s:.0f} s.", 12, DIM)]
    for x, (label, colour) in enumerate((("highest cell", HIGH), ("lowest cell", LOW))):
        out.append(f'<rect x="{20 + x * 130}" y="62" width="12" height="12" rx="3" fill="{colour}"/>')
        out.append(text(38 + x * 130, 72, label))
    for v in (3.0, 3.4, 3.8, 4.2):
        out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}"/>')
        out.append(text(LEFT - 8, Y(v) + 4, f"{v:.1f} V", 11, DIM, anchor="end"))
    hours = 0
    while hours * 1800 <= end:
        t = hours * 1800
        out.append(text(X(t), H - BOTTOM + 18, f"{t / 3600:g} h", 11, DIM, anchor="middle"))
        hours += 1
    first = 0
    for i, row in enumerate(rows + [None]):
        if row is None or row["step"] != rows[first]["step"]:
            a, b = rows[first]["time_s"], rows[i - 1]["time_s"]
            out.append(text((X(a) + X(b)) / 2, TOP - 8, rows[first]["step"], 11, DIM, anchor="middle"))
            if row is not None:
                out.append(f'<line x1="{X(b):.1f}" x2="{X(b):.1f}" y1="{TOP - 18}" y2="{H - BOTTOM}" '
                           f'stroke="{GRID}"/>')
            first = i
    for key, colour in (("max_cell_v", HIGH), ("min_cell_v", LOW)):
        points = " ".join(f"{X(r['time_s']):.1f},{Y(r[key]):.1f}" for r in rows)
        out.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2"/>')
    for t, label in ((starts_s, "fault starts"), (flagged_s, "flagged")):
        out.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{TOP}" y2="{H - BOTTOM}" '
                   f'stroke="{INK}" stroke-dasharray="4 4"/>')
        out.append(text(X(t) + 5, H - BOTTOM - 8, label, 11, INK, 700))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'font-family="Inter, system-ui, -apple-system, Segoe UI, sans-serif">'
           f'<rect width="100%" height="100%" fill="#ffffff"/>' + "".join(out) + "</svg>\n")
    (ROOT / "docs/img").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs/img/leaky-group.svg").write_text(svg, encoding="utf-8")
    print(f"flagged at {flagged_s:.0f} s, run ended at {end} s")


if __name__ == "__main__":
    main()
