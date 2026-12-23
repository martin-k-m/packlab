"""Draw docs/img/balancing.svg from the same simulated runs as scripts/balancing.py.

    python3 scripts/plot_balancing.py
"""
from balancing import CYCLES, SEEDS, mean, measure
from plot import DIM, GRID, HIGH, INK, LOW, ROOT, text

W, H, TOP, BOTTOM = 820, 380, 134, 52
PANEL_X, PANEL_W = (58, 328, 598), 198


def panel(left, title, low, high, ticks, unit, lines):
    """One small line chart. `lines` is a list of (values per cycle, colour, dashes)."""
    X = lambda n: left + PANEL_W * (n - 1) / (CYCLES - 1)
    Y = lambda v: TOP + (H - TOP - BOTTOM) * (high - v) / (high - low)
    out = [text(left - 36, TOP - 18, title, 12, weight=700)]
    for v in ticks:
        out.append(f'<line x1="{left}" x2="{left + PANEL_W}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}"/>')
        out.append(text(left - 6, Y(v) + 4, f"{v:g} {unit}", 11, DIM, anchor="end"))
    for n in (1, 2, 4, 6, 8, CYCLES):
        out.append(text(X(n), H - BOTTOM + 18, str(n), 11, DIM, anchor="middle"))
    out.append(text(left + PANEL_W / 2, H - BOTTOM + 36, "charge and discharge cycle", 11, DIM,
                    anchor="middle"))
    for values, colour, dashes in lines:
        points = " ".join(f"{X(n):.1f},{Y(v):.1f}" for n, v in enumerate(values, 1))
        out.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2" '
                   f'stroke-dasharray="{dashes}"/>')
    return out


def main():
    results = measure()

    def series(kind, balancing, key, scale=1.0):
        return [scale * mean(results[kind, balancing], i, key) for i in range(CYCLES)]

    out = [text(20, 28, "Passive balancing: what it fixes and what it does not", 18, weight=700),
           text(20, 48, f"Simulated 13S4P pack, 0.1 A bleed per group, mean of {len(SEEDS)} seeds. "
                        "Capacity is one 12 A discharge. Capacity axes start at 10 Ah.", 12, DIM)]
    for x, colour, label in ((20, HIGH, "balancing on"), (150, LOW, "balancing off")):
        out.append(f'<rect x="{x}" y="66" width="12" height="12" rx="3" fill="{colour}"/>')
        out.append(text(x + 18, 76, label))
    out.append(f'<line x1="286" x2="306" y1="72" y2="72" stroke="{INK}" stroke-width="2" '
               f'stroke-dasharray="5 4"/>')
    out.append(text(312, 76, "matched pack, for reference"))

    matched = (series("matched", False, "capacity_ah"), INK, "5 4")
    out += panel(PANEL_X[0], "Uneven charge: cell spread", 0, 100, (0, 25, 50, 75, 100), "mV", [
        (series("uneven charge", False, "spread_v", 1000), LOW, "none"),
        (series("uneven charge", True, "spread_v", 1000), HIGH, "none")])
    for left, kind, title in ((PANEL_X[1], "uneven charge", "Uneven charge: capacity"),
                              (PANEL_X[2], "weak group", "One weak group: capacity")):
        out += panel(left, title, 10.0, 11.75, (10.0, 10.5, 11.0, 11.5), "Ah", [
            matched,
            (series(kind, False, "capacity_ah"), LOW, "none"),
            (series(kind, True, "capacity_ah"), HIGH, "none")])

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'font-family="Inter, system-ui, -apple-system, Segoe UI, sans-serif">'
           f'<rect width="100%" height="100%" fill="#ffffff"/>' + "".join(out) + "</svg>\n")
    (ROOT / "docs/img/balancing.svg").write_text(svg, encoding="utf-8")
    print("wrote docs/img/balancing.svg")


if __name__ == "__main__":
    main()
