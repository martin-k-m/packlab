"""Draw docs/img/soc-error.svg: estimation error over time in three simulated runs.

    python3 scripts/plot_soc.py

Neither run is picked by hand. Each is the middle one of the reported runs of its
case when they are sorted by the filter's RMS error.
"""
import math

from plot import DIM, GRID, HIGH, INK, LOW, ROOT, text
from soc_study import REPORT_SEEDS, estimators, simulate, study

W, H, LEFT, RIGHT = 1000, 860, 62, 104
PANEL_H, TOPS = 160, (150, 390, 630)
PROFILE = "cycle"
PHASES = ((0, "discharge"), (3600, "rest"), (4800, "charge"), (7800, "rest"), (9000, "discharge"))
PANELS = (("expected", "wrong start", "Normal voltage curve, wrong starting guess"),
          ("flat curve", "wrong start", "Flat voltage curve (lithium iron phosphate shape), wrong starting guess"),
          ("flat curve", "right start", "Flat voltage curve, right starting guess"))


def middle_seed(results, case, start):
    runs = results[case, start, PROFILE]
    order = sorted(range(len(runs)), key=lambda i: runs[i]["filter"][0])
    return REPORT_SEEDS[order[len(order) // 2]]


def traces(case, start, seed):
    """{method: error in points at every second} and the filter's 2 sigma."""
    model, guesses, record = simulate(case, PROFILE, seed)
    made = estimators(model, guesses[start])
    first = 100 * (guesses[start] - record[0][2])
    errors = {"count only": [first], "filter": [first]}
    band = [200 * made["filter"].sigma()]
    for amps, volts, truth in record:
        for name in errors:
            errors[name].append(100 * (made[name].update(amps, volts, 1.0) - truth))
        band.append(200 * made["filter"].sigma())
    return errors, band


def rms(values):
    return math.sqrt(sum(v * v for v in values) / len(values))


def panel(top, title, errors, band, limit, seed):
    """One run: error against time, with the filter's 2 sigma shaded."""
    end = len(band) - 1
    X = lambda t: LEFT + (W - LEFT - RIGHT) * t / end
    Y = lambda e: top + PANEL_H * (limit - e) / (2 * limit)
    clip = lambda e: max(-limit, min(limit, e))
    out = [text(20, top - 30, title, 14, weight=700),
           text(W - RIGHT, top - 30, f"RMS error in this run: count only {rms(errors['count only']):.1f}, "
                f"filter {rms(errors['filter']):.1f} points (seed {seed})", 12, DIM, anchor="end")]
    times = range(0, end + 1, 10)
    edge = [f"{X(t):.1f},{Y(clip(band[t])):.1f}" for t in times]
    edge += [f"{X(t):.1f},{Y(clip(-band[t])):.1f}" for t in reversed(times)]
    out.append(f'<polygon points="{" ".join(edge)}" fill="{HIGH}" opacity="0.13"/>')
    for e in (-limit, -limit / 2, 0, limit / 2, limit):
        colour = DIM if e == 0 else GRID
        out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{Y(e):.1f}" y2="{Y(e):.1f}" stroke="{colour}"/>')
        out.append(text(LEFT - 8, Y(e) + 4, f"{e:+g}" if e else "0", 11, DIM, anchor="end"))
    for start, name in PHASES:
        out.append(f'<line x1="{X(start):.1f}" x2="{X(start):.1f}" y1="{top - 16}" y2="{top + PANEL_H}" '
                   f'stroke="{GRID}"/>')
        out.append(text(X(start) + 5, top - 6, name, 11, DIM))
    last = {name: values[end] for name, values in errors.items()}
    for name, colour in (("count only", LOW), ("filter", HIGH)):
        points = " ".join(f"{X(t):.1f},{Y(clip(errors[name][t])):.1f}" for t in times)
        out.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2" '
                   f'stroke-linejoin="round"/>')
    # Names at the line ends, pushed apart if the two lines end close together.
    ys = {name: Y(clip(value)) + 4 for name, value in last.items()}
    if abs(ys["count only"] - ys["filter"]) < 14:
        middle = (ys["count only"] + ys["filter"]) / 2
        above = "count only" if last["count only"] >= last["filter"] else "filter"
        ys = {name: middle + (-7 if name == above else 7) for name in ys}
    for name, y in ys.items():
        out.append(text(W - RIGHT + 8, y, name, 12, INK, 700))
    return out


def main():
    results = study(cases=("expected", "flat curve"))
    drawn = []
    for case, start, title in PANELS:
        seed = middle_seed(results, case, start)
        drawn.append((title, seed, traces(case, start, seed)))
    largest = max(abs(e) for _, _, (errors, _) in drawn for values in errors.values() for e in values)
    limit = 10 * math.ceil(largest / 10)

    out = [text(20, 28, "State of charge error over time, three simulated runs", 18, weight=700),
           text(20, 49, "Simulated 13S4P pack, error in points (estimate minus truth). Both methods get the "
                        "same noisy readings and the same starting guess.", 12, DIM),
           text(20, 66, "Each panel is the middle run of 100 when sorted by the filter's error.", 12, DIM)]
    for x, colour, label in ((20, LOW, "count only (coulomb counting)"), (250, HIGH, "Kalman filter")):
        out.append(f'<rect x="{x}" y="80" width="12" height="12" rx="3" fill="{colour}"/>')
        out.append(text(x + 18, 90, label))
    out.append(f'<rect x="370" y="80" width="24" height="12" fill="{HIGH}" opacity="0.13"/>')
    out.append(text(400, 90, "the error the filter believes it may have (2 sigma)"))
    for top, (title, seed, (errors, band)) in zip(TOPS, drawn):
        out += panel(top, title, errors, band, limit, seed)
    for hour in (0, 0.5, 1, 1.5, 2, 2.5, 3):
        x = LEFT + (W - LEFT - RIGHT) * hour / 3
        out.append(text(x, TOPS[-1] + PANEL_H + 18, f"{hour:g} h", 11, DIM, anchor="middle"))

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'font-family="Inter, system-ui, -apple-system, Segoe UI, sans-serif">'
           f'<rect width="100%" height="100%" fill="#ffffff"/>' + "".join(out) + "</svg>\n")
    (ROOT / "docs/img/soc-error.svg").write_text(svg, encoding="utf-8")
    print("wrote docs/img/soc-error.svg, seeds " + ", ".join(str(seed) for _, seed, _ in drawn))


if __name__ == "__main__":
    main()
