import inspect
import types

import pytest

from packlab import ekf
from packlab.cell import Cell, CellParams, ocv_from_soc, parallel_group

MODEL = parallel_group(CellParams(), 4)


# The checks. Each takes the filter module, so a broken copy can be handed in.

def watch(module, guess, amps_at, seconds, true_soc=0.5):
    """The filter watches a cell that matches its model exactly, with no noise."""
    cell = Cell(MODEL, true_soc)
    filt = module.SocEkf(MODEL, guess)
    errors = []
    for t in range(seconds):
        cell.step(amps_at(t), 1.0)
        filt.update(amps_at(t), cell.voltage(amps_at(t)), 1.0)
        errors.append(abs(filt.soc - cell.soc))
    return errors


def wrong_start_is_corrected_at_rest(module):
    for guess in (0.3, 0.7):
        assert watch(module, guess, lambda t: 0.0, 1800)[-1] < 0.01


def right_start_stays_right_under_load(module):
    pulses = lambda t: -12.0 if t % 120 < 60 else 6.0
    assert max(watch(module, 0.8, pulses, 1800, true_soc=0.8)) < 0.005


def with_the_voltage_ignored_it_counts_charge(module):
    filt = module.SocEkf(MODEL, 0.5, r=1e12)  # a huge r: do not listen to the voltage
    for _ in range(1800):
        filt.update(-6.0, 3.0, 1.0)
    assert filt.soc == pytest.approx(0.25, abs=1e-6)


def one_correction_matches_the_hand_calculation(module):
    """A step of zero seconds, so only the correction happens. The slope comes
    from the curve itself, not from the filter's own slope function."""
    soc, extra_v = 0.55, 0.010
    h = (ocv_from_soc(soc + 1e-4) - ocv_from_soc(soc - 1e-4)) / 2e-4
    gain = ekf.P_SOC * h / (h * h * ekf.P_SOC + ekf.P_RC + ekf.R_V2)
    filt = module.SocEkf(MODEL, soc)
    filt.update(0.0, ocv_from_soc(soc) + extra_v, 0.0)
    assert filt.soc == pytest.approx(soc + gain * extra_v, rel=1e-6)


def slope_matches_the_curve(module):
    for soc in (0.02, 0.07, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95):
        h = (ocv_from_soc(soc + 1e-4) - ocv_from_soc(soc - 1e-4)) / 2e-4
        assert module.ocv_slope(MODEL.ocv, soc) == pytest.approx(h)


CHECKS = {
    "rest": wrong_start_is_corrected_at_rest,
    "load": right_start_stays_right_under_load,
    "count": with_the_voltage_ignored_it_counts_charge,
    "hand": one_correction_matches_the_hand_calculation,
    "slope": slope_matches_the_curve,
}


@pytest.mark.parametrize("check", CHECKS)
def test_the_filter_passes(check):
    CHECKS[check](ekf)


# Planted bugs: one line of packlab/ekf.py changed, and the checks that must fail.
BUGS = {
    "correction has the wrong sign": (
        "error = cell_v - predicted", "error = predicted - cell_v",
        {"rest", "hand"}),
    "charge counted with the wrong sign": (
        "self.soc += current_a * dt", "self.soc -= current_a * dt",
        {"count", "load"}),
    "I*R has the wrong sign": (
        "+ m.r0_ohm * current_a", "- m.r0_ohm * current_a",
        {"load"}),
    "voltage slope is half of the truth": (
        "return (y1 - y0) / (x1 - x0)", "return 0.5 * (y1 - y0) / (x1 - x0)",
        {"hand", "slope"}),
    "voltage slope from the next table segment": (
        "while i < len(table) - 1 and soc > table[i][0]:",
        "while i < len(table) - 1 and soc > table[i - 1][0]:",
        {"slope"}),
}


def planted(old, new):
    """packlab/ekf.py with one line changed, loaded as a separate module."""
    source = inspect.getsource(ekf)
    assert source.count(old) == 1, f"nothing to plant at {old!r}"
    module = types.ModuleType("planted_ekf")
    module.__package__ = "packlab"  # so that its "from .cell import" still works
    exec(compile(source.replace(old, new), "planted_ekf.py", "exec"), module.__dict__)
    return module


def caught_by(module):
    failed = set()
    for name, check in CHECKS.items():
        try:
            check(module)
        except AssertionError:
            failed.add(name)
    return failed


@pytest.mark.parametrize("bug", BUGS)
def test_a_planted_bug_is_caught(bug):
    old, new, expected = BUGS[bug]
    assert caught_by(planted(old, new)) == expected
