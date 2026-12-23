"""Compare three ways to estimate state of charge against the simulator's true value.

    python3 scripts/soc_study.py                      print the table (about 2 minutes)
    python3 scripts/soc_study.py --write FILE         also save it
    python3 scripts/soc_study.py --check FILE         fail if it differs from the saved one

All of it is simulation. The three estimators get the same noisy readings and the
same starting guess, and all believe the same nominal cell. The simulated pack is
the one that differs from it. Every run is scored twice: from a wrong starting
guess and from the right one.

  count only     coulomb counting
  count + rest   the gauge in packlab/soc.py: counting, pulled to the voltage after a rest
  filter         the extended Kalman filter in packlab/ekf.py

The error sizes below are chosen round values, not from any datasheet. They were
set before the reported runs were looked at.
"""
import argparse
import math
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from packlab.bench import Bench  # noqa: E402
from packlab.cell import OCV_TABLE, CellParams, parallel_group  # noqa: E402
from packlab.ekf import SocEkf  # noqa: E402
from packlab.pack import Pack  # noqa: E402
from packlab.soc import SocEstimator  # noqa: E402

TUNE_SEEDS = range(10_000, 10_020)  # for scripts/soc_tune.py only
REPORT_SEEDS = range(100)           # the numbers in the README

CURRENT_OFFSET_A = 0.2  # current sensor offset, up to this either way, fixed for a run
CURRENT_NOISE_A = 0.05  # one standard deviation, new every second
VOLT_OFFSET_V = 0.005   # same on all cells, up to this either way, fixed for a run
VOLT_NOISE_V = 0.005    # per cell, new every second
START_ERROR = 0.20      # the starting guess is wrong by up to 20 points either way
CURVE_SHIFT_V = 0.010   # the true voltage curve sits up to this far above or below
CURVE_BUMP_V = 0.005    # plus this much per table point, one standard deviation
WRONG_CURVE_V = 0.040   # "wrong curve": a further 40 mV one way or the other
AFTER_S = 600           # "worst after 10 min" skips this much at the start

# A made-up flat curve, shaped like the ones lithium iron phosphate cells have.
FLAT_TABLE = (
    (0.00, 2.50), (0.05, 3.00), (0.10, 3.20), (0.20, 3.25), (0.30, 3.28), (0.40, 3.29),
    (0.50, 3.30), (0.60, 3.31), (0.70, 3.33), (0.80, 3.34), (0.90, 3.35), (0.95, 3.38),
    (1.00, 3.60),
)

SERIES, PARALLEL = 13, 4
MODEL = parallel_group(CellParams(), PARALLEL)  # what the estimators believe


# Each profile returns the true starting charge and one current for every second.
def cycle(rng):
    """Discharge at 0.5C, rest, charge, rest, discharge. 3 hours."""
    amps = [-6.0] * 3600 + [0.0] * 1200 + [6.0] * 3000 + [0.0] * 1200 + [-6.0] * 1800
    return rng.uniform(0.75, 0.90), amps


def drive(rng):
    """Random pulses of 5 to 30 s, some charging, some stops. 1.5 hours."""
    amps = []
    while len(amps) < 5400:
        pick = rng.random()
        if pick < 0.2:
            level = 0.0
        elif pick < 0.4:
            level = rng.uniform(0.0, 8.0)
        elif pick < 0.46:
            level = -rng.uniform(14.0, 24.0)
        else:
            level = -rng.uniform(0.0, 14.0)
        amps += [level] * rng.randint(5, 30)
    return rng.uniform(0.80, 0.95), amps[:5400]


def light(rng):
    """A small steady load and no rest. 4 hours."""
    return rng.uniform(0.55, 0.90), [-1.0] * 14400


def shallow(rng):
    """Ten minutes in, ten minutes out, around the middle, no rest. 3 hours."""
    return rng.uniform(0.40, 0.60), ([6.0] * 600 + [-6.0] * 600) * 9


PROFILES = {"cycle": cycle, "drive": drive, "light": light, "shallow": shallow}

# What differs between the cases. Each is scored from both starting guesses.
CASES = ("expected", "flat curve", "wrong curve", "old pack")
STARTS = ("wrong start", "right start")


def true_curve(table, shift, bumps):
    """The pack's real curve: the table moved and bent a little, still always rising."""
    out, last = [], 0.0
    for (soc, volts), bump in zip(table, bumps):
        last = max(volts + shift + bump, last + 0.001)
        out.append((soc, last))
    return tuple(out)


def simulate(case, profile, seed):
    """One run. Returns (model, {start: guess}, [(amps read, volts read, true soc)])."""
    rng = random.Random(f"{seed}/{profile}")  # the same draws for every case
    start, currents = PROFILES[profile](rng)
    offset_a = rng.uniform(-CURRENT_OFFSET_A, CURRENT_OFFSET_A)
    offset_v = rng.uniform(-VOLT_OFFSET_V, VOLT_OFFSET_V)
    start_error = rng.uniform(-START_ERROR, START_ERROR)
    capacity = rng.uniform(0.90, 1.05)  # true value as a share of nominal
    r0, r1, c1 = rng.uniform(0.7, 1.5), rng.uniform(0.7, 1.5), rng.uniform(0.7, 1.3)
    shift = rng.uniform(-CURVE_SHIFT_V, CURVE_SHIFT_V)
    bumps = [rng.gauss(0, CURVE_BUMP_V) for _ in FLAT_TABLE]
    side = rng.choice((-1, 1))
    age = rng.random()

    table = tuple(OCV_TABLE)
    if case == "flat curve":
        table = FLAT_TABLE
    elif case == "wrong curve":
        shift += side * WRONG_CURVE_V
    elif case == "old pack":  # 20 to 30 % of the capacity gone, resistance 2 to 3 times
        capacity, r0, r1 = 0.70 + 0.10 * age, 2.0 + age, 2.0 + age

    pack = Pack(SERIES, PARALLEL, start, seed)
    curve = true_curve(table, shift, bumps)
    for group in pack.groups:
        p = group.p
        group.p = replace(p, capacity_ah=p.capacity_ah * capacity, r0_ohm=p.r0_ohm * r0,
                          r1_ohm=p.r1_ohm * r1, c1_farad=p.c1_farad * c1, ocv=curve)
    bench = Bench(pack, seed)
    bench.current_offset, bench.current_noise_a = offset_a, CURRENT_NOISE_A
    bench.voltage_offset_v, bench.voltage_noise_v = offset_v, VOLT_NOISE_V

    truth = pack.mean_soc()
    guesses = {"wrong start": min(1.0, max(0.0, truth + start_error)), "right start": truth}
    record = []
    for amps in currents:
        bench.current = amps
        pack.step(amps, 1.0)
        m = bench.sense()
        record.append((m.current_a, sum(m.cell_v) / SERIES, pack.mean_soc()))
    return replace(MODEL, ocv=table), guesses, record


def estimators(model, guess):
    return {
        "count only": SocEstimator(model.capacity_ah, guess, gain=0.0),
        "count + rest": SocEstimator(model.capacity_ah, guess, ocv=model.ocv),
        "filter": SocEkf(model, guess),
    }


def track(estimator, record):
    """Errors at every second, and the share of seconds inside the filter's own 2 sigma."""
    errors, inside = [], 0
    for amps, volts, truth in record:
        error = estimator.update(amps, volts, 1.0) - truth
        errors.append(error)
        if isinstance(estimator, SocEkf):
            inside += abs(error) <= 2 * estimator.sigma()
    return errors, inside / len(errors)


def summary(errors):
    """(mean squared error, worst, worst after the first 10 minutes)"""
    return (sum(e * e for e in errors) / len(errors),
            max(abs(e) for e in errors),
            max(abs(e) for e in errors[AFTER_S:]))


def one_run(job):
    """Simulate once and score every estimator on it, from both starting guesses."""
    model, guesses, record = simulate(*job)
    scores = {}
    for start, guess in guesses.items():
        scores[start] = {}
        for name, estimator in estimators(model, guess).items():
            errors, inside = track(estimator, record)
            scores[start][name] = summary(errors) + (inside,)
    return scores


def study(cases=CASES, seeds=REPORT_SEEDS, workers=None):
    """{(case, start, profile): one score dict per seed}"""
    jobs = [(case, profile, seed) for case in cases for profile in PROFILES for seed in seeds]
    workers = workers or min(6, os.cpu_count() or 1)
    with ProcessPoolExecutor(workers) as pool:
        scores = pool.map(one_run, jobs, chunksize=2)
        results = {}
        for (case, profile, _), score in zip(jobs, scores):
            for start in STARTS:
                results.setdefault((case, start, profile), []).append(score[start])
    return results


def row(runs, name):
    """RMS, worst and worst after 10 minutes, all in points of state of charge."""
    rms = 100 * math.sqrt(sum(r[name][0] for r in runs) / len(runs))
    return rms, 100 * max(r[name][1] for r in runs), 100 * max(r[name][2] for r in runs)


def lost_to(runs, other):
    """In how many runs the filter's RMS error was the larger one."""
    return sum(r["filter"][0] > r[other][0] for r in runs)


def table(results, seeds):
    lines = [f"Simulation only. {len(seeds)} seeds (from {seeds[0]}) for every profile.",
             "Errors in points of state of charge (estimate minus truth).",
             "'lost' = runs where the filter's RMS error was larger than this method's.",
             "'inside' = share of seconds the truth was within the filter's own 2 sigma.",
             "",
             f"{'case':13}{'start':7}{'profile':9}{'method':14}{'RMS':>6}{'worst':>7}{'after 10 min':>14}"
             f"{'lost':>10}{'inside':>8}"]
    for case in CASES:
        for start in STARTS:
            groups = {profile: results[case, start, profile] for profile in PROFILES}
            groups["all"] = [r for runs in groups.values() for r in runs]
            for profile, runs in groups.items():
                for name in ("count only", "count + rest", "filter"):
                    rms, worst, late = row(runs, name)
                    line = (f"{case:13}{start.split()[0]:7}{profile:9}{name:14}"
                            f"{rms:>6.1f}{worst:>7.1f}{late:>14.1f}")
                    if name == "filter":
                        inside = 100 * sum(r[name][3] for r in runs) / len(runs)
                        line += f"{'':10}{inside:>7.0f}%"
                    else:
                        line += f"{lost_to(runs, name):>6}/{len(runs)}"
                    lines.append(line)
            lines.append("")
    rests = results["expected", "wrong start", "cycle"]
    fired = sum(r["count + rest"][0] != r["count only"][0] for r in rests)
    lines.append(f"The rest correction changed anything in {fired} of {len(rests)} "
                 "'expected' cycle runs from a wrong start.")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", help="save the table here")
    parser.add_argument("--check", help="exit 1 if the table differs from this file")
    args = parser.parse_args(argv)
    text = table(study(), REPORT_SEEDS)
    print(text, end="")
    if args.write:
        Path(args.write).write_text(text, encoding="utf-8")
    if args.check and Path(args.check).read_text(encoding="utf-8") != text:
        print(f"DIFFERS from {args.check}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
