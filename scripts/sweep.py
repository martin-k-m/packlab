"""Many random packs: every fault on 50 of them, and 200 healthy ones.

    python3 scripts/sweep.py

A pack is made random by its seed, which sets each group's capacity, resistance
and starting charge, and the sensor noise. Exits 1 if a fault is missed, if
anything is flagged before the fault starts, or if a healthy pack is flagged.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from packlab.runner import FAULTS, run  # noqa: E402

FAULT_SEEDS = range(50)
HEALTHY_SEEDS = range(200)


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
    flagged = sum(not run(seed=seed).passed for seed in HEALTHY_SEEDS)
    print(f"{'healthy':24}{flagged} of {len(HEALTHY_SEEDS)} flagged")
    return 0 if ok and flagged == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
