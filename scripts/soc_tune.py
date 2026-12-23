"""Pick the filter's two settings, on runs that are never reported.

    python3 scripts/soc_tune.py

q is how fast the filter stops trusting its charge count. r is the variance it
gives to the voltage reading. Every pair in the grid is scored by RMS error over
the tuning seeds of the "expected" case, all four profiles. Several pairs tie:
the difference between them is noise. Of the pairs within 0.01 points of the
best, the rule takes the one with the largest r, the one that trusts the voltage
least. That is what packlab/ekf.py uses. Exits 1 if it is not.

It also scores the grid on the flat curve, to show whether settings of its own
would have helped there. The filter does not use those.
"""
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

from soc_study import PROFILES, TUNE_SEEDS, simulate, summary, track

from packlab.ekf import Q_SOC, R_V2, SocEkf

TIE_POINTS = 0.01
Q_GRID = (1e-11, 1e-10, 1e-9, 1e-8, 1e-7, 1e-6)
R_GRID = (1e-5, 3e-5, 1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 1e-1, 3e-1)


def one_run(job):
    """Mean squared error of every (q, r) pair on one run, from the wrong start."""
    model, guesses, record = simulate(*job)
    guess = guesses["wrong start"]
    return {(q, r): summary(track(SocEkf(model, guess, q, r), record)[0])[0]
            for q in Q_GRID for r in R_GRID}


def grid(case):
    """{(q, r): RMS error in points}"""
    jobs = [(case, profile, seed) for profile in PROFILES for seed in TUNE_SEEDS]
    with ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        runs = list(pool.map(one_run, jobs))
    return {key: 100 * math.sqrt(sum(r[key] for r in runs) / len(runs)) for key in runs[0]}


def pick(scores):
    """The (q, r) with the largest r among those that tie with the best."""
    limit = min(scores.values()) + TIE_POINTS
    return max((key for key in scores if scores[key] <= limit), key=lambda key: key[1])


def main():
    best = {}
    for case in ("expected", "flat curve"):
        scores = grid(case)
        best[case] = pick(scores)
        print(f"{case}: RMS error in points, {len(TUNE_SEEDS)} tuning seeds per profile")
        print(f"{'q':>8} " + "".join(f"{f'r={r:g}':>9}" for r in R_GRID))
        for q in Q_GRID:
            print(f"{q:>8g} " + "".join(f"{scores[q, r]:>9.2f}" for r in R_GRID))
        q, r = best[case]
        print(f"picked: q={q:g} r={r:g}, {scores[best[case]]:.2f} points "
              f"(lowest {min(scores.values()):.2f}); "
              f"ekf.py's q={Q_SOC:g} r={R_V2:g} gives {scores[Q_SOC, R_V2]:.2f}\n")
    return 0 if best["expected"] == (Q_SOC, R_V2) else 1


if __name__ == "__main__":
    sys.exit(main())
