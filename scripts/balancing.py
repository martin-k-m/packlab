"""Charge and discharge packs again and again, with and without balancing.

    python3 scripts/balancing.py

All of it is simulation. Three kinds of pack:
  matched        only the small spread every Pack has
  uneven charge  every group starts up to 4 points above or below half charge
  weak group     every group starts at half charge, one holds 10 % less
Exits 1 if a result that the README states no longer holds.
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from packlab.balance import BalanceRule, Balancer  # noqa: E402
from packlab.bench import Bench  # noqa: E402
from packlab.pack import Pack  # noqa: E402
from packlab.runner import default_script, start_step, step_done  # noqa: E402

SEEDS = range(10)
CYCLES = 10
SHOWN = (1, 2, 3, 5, CYCLES)
UNEVEN = 0.04     # state of charge, chosen: up to 4 points either way
WEAK = 0.90       # the weak group has this share of its capacity
WEAK_GROUP = 6
CASES = [("matched", False), ("uneven charge", False), ("uneven charge", True),
         ("weak group", False), ("weak group", True)]  # (pack, balancing)


def make_pack(kind, seed):
    pack = Pack(seed=seed)
    if kind == "uneven charge":
        rng = random.Random(seed + 2000)
        for group in pack.groups:
            group.soc += rng.uniform(-UNEVEN, UNEVEN)
    elif kind == "weak group":
        pack.groups[WEAK_GROUP].p.capacity_ah *= WEAK
    return pack


def cycle(bench):
    """One charge, rest, discharge, rest. Returns what was measured in it.

    Voltages here are the true ones from the model, not the sensor readings.
    """
    out = {"capacity_ah": 0.0, "bled_ah": 0.0, "bled_min_v": float("inf"),
           "max_v": 0.0, "tripped": False}
    for step in default_script(bench.pack):
        start_step(bench, step)
        for elapsed in range(1, step.max_s + 1):
            m, trips = bench.tick(1.0)
            out["tripped"] |= bool(trips)  # an open switch ends a charge: current drops
            out["max_v"] = max(out["max_v"], *bench.pack.cell_voltages(bench.current))
            if step.kind == "discharge":
                out["capacity_ah"] += max(-bench.current, 0.0) / 3600
            for group in bench.pack.groups:
                if group.bleed_a:
                    out["bled_ah"] += group.bleed_a / 3600
                    out["bled_min_v"] = min(out["bled_min_v"], group.voltage(bench.current))
            if step_done(bench, step, m, elapsed):
                break
        else:
            if step.kind != "rest":
                raise RuntimeError(f"{step.kind} did not finish")
        if step.kind == "rest" and "spread_v" not in out:  # the rest after charging
            volts = bench.pack.cell_voltages(0.0)
            out["spread_v"] = max(volts) - min(volts)
    return out


def run(kind, seed, balancing, cycles=CYCLES):
    bench = Bench(make_pack(kind, seed), seed, Balancer() if balancing else None)
    return [cycle(bench) for _ in range(cycles)]


def measure():
    """{(pack, balancing): for every seed, a list of cycles}"""
    return {case: [run(case[0], seed, case[1]) for seed in SEEDS] for case in CASES}


def mean(runs, index, key):
    return sum(r[index][key] for r in runs) / len(runs)


def main():
    print(f"Simulation. {len(SEEDS)} seeds, {CYCLES} cycles. Mean over seeds, "
          "except max V: the highest any group reached in any seed.")
    print(f"{'pack':15}{'balancing':10}{'cycle':>5}{'spread mV':>11}{'capacity Ah':>13}"
          f"{'max V':>8}{'bled Ah':>9}{'trips':>7}")
    results = measure()
    for (kind, balancing), runs in results.items():
        for n in SHOWN:
            print(f"{kind:15}{'on' if balancing else 'off':10}{n:>5}"
                  f"{mean(runs, n - 1, 'spread_v') * 1000:>11.1f}"
                  f"{mean(runs, n - 1, 'capacity_ah'):>13.2f}"
                  f"{max(r[n - 1]['max_v'] for r in runs):>8.3f}"
                  f"{mean(runs, n - 1, 'bled_ah'):>9.2f}"
                  f"{sum(r[n - 1]['tripped'] for r in runs):>7}")

    def last(kind, balancing):
        return [r[-1]["capacity_ah"] for r in results[kind, balancing]]

    print(f"\nIn cycle {CYCLES}, lowest to highest over the seeds:")
    gains = {}
    for kind in ("uneven charge", "weak group"):
        gains[kind] = [on - off for off, on in zip(last(kind, False), last(kind, True))]
        print(f"  {kind}: balancing adds {min(gains[kind]):.2f} to {max(gains[kind]):.2f} Ah")
    short = [m - w for m, w in zip(last("matched", False), last("weak group", True))]
    print(f"  weak group, balanced, is still {min(short):.2f} to {max(short):.2f} Ah "
          "short of the matched pack")
    lowest = min(c["bled_min_v"] for runs in results.values() for r in runs for c in r)
    print(f"  lowest voltage of any group while it was bled: {lowest:.3f} V")

    spreads = zip(results["uneven charge", False], results["uneven charge", True])
    holds = {
        "balancing narrows the spread in every uneven pack":
            all(on[-1]["spread_v"] < off[-1]["spread_v"] for off, on in spreads),
        "balancing adds capacity to every uneven pack": min(gains["uneven charge"]) > 0,
        "a weak group stays short of a matched pack": min(short) > 0,
        "no group is bled below the floor": lowest > BalanceRule().floor_v - 0.01,
    }
    for claim, true in holds.items():
        if not true:
            print(f"NO LONGER TRUE: {claim}")
    return 0 if all(holds.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
