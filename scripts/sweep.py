"""Many random packs: every fault on 50 of them, and 200 healthy ones.

    python3 scripts/sweep.py

A pack is made random by its seed, which sets each group's capacity, resistance
and starting charge, and the sensor noise. Exits 1 if a fault is missed, if
anything is flagged before the fault starts, if a healthy pack is flagged, or if
docs/EXPLAIN.md no longer states how close the healthy runs came to the limits.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from packlab.runner import FAULTS, CheckLimits, run  # noqa: E402

EXPLAIN = Path(__file__).resolve().parent.parent / "docs" / "EXPLAIN.md"

FAULT_SEEDS = range(50)
HEALTHY_SEEDS = range(200)


def margins(reports):
    """One line: the closest any of these runs came to each test limit."""
    lim = CheckLimits()
    worst = {name: max(r.worst[name] for r in reports) for name in reports[0].worst}
    return (f"cell spread {worst['cell_spread']:.3f} V (limit {lim.cell_spread_v:.2f}), "
            f"temperature spread {worst['temp_spread']:.1f} C (limit {lim.temp_spread_c:g}), "
            f"sum mismatch {worst['sum_mismatch']:.3f} V (limit {lim.sum_error_v:.2f}), "
            f"current mismatch {worst['current_mismatch']:.3f} A (limit {lim.current_error_a:g}), "
            f"highest cell {worst['cell_high']:.3f} V (limit {lim.cell_max_v:.2f}), "
            f"state of charge error {max(r.soc_error_max for r in reports) * 100:.2f} points")


def main():
    ok = True
    for name, fault in FAULTS.items():
        caught = early = 0
        for seed in FAULT_SEEDS:
            found = run(fault=name, seed=seed).anomalies
            early += any(time_s < fault.at_s for time_s, _ in found.values())
            caught += fault.expect in found and found[fault.expect][0] >= fault.at_s
        print(f"{name:24}{caught} of {len(FAULT_SEEDS)} caught, {early} flagged before the fault",
              flush=True)
        ok = ok and caught == len(FAULT_SEEDS) and early == 0
    healthy = [run(seed=seed) for seed in HEALTHY_SEEDS]
    flagged = sum(not report.passed for report in healthy)
    print(f"{'healthy':24}{flagged} of {len(HEALTHY_SEEDS)} flagged")
    line = margins(healthy)
    print(f"closest the healthy runs came: {line}")
    documented = line in EXPLAIN.read_text(encoding="utf-8")
    if not documented:
        print(f"DIFFERS from {EXPLAIN.name}")
    return 0 if ok and flagged == 0 and documented else 1


if __name__ == "__main__":
    sys.exit(main())
