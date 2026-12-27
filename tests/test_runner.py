import re
from pathlib import Path

import pytest

from packlab.__main__ import main
from packlab.runner import FAULTS, Fault, Step, run


@pytest.mark.parametrize("seed", range(10))
def test_healthy_pack_raises_nothing(seed):
    report = run(seed=seed)
    assert report.anomalies == {}
    assert not report.aborted
    assert report.ah_out > 11.0  # it really did a near-full 12 Ah discharge


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("name", sorted(FAULTS))
def test_injected_fault_is_caught(name, seed):
    report = run(fault=name, seed=seed)
    assert FAULTS[name].expect in report.anomalies
    # Nothing may be flagged before the fault was injected.
    assert all(time_s > FAULTS[name].at_s for time_s, _ in report.anomalies.values())


@pytest.mark.parametrize("name, trip", [
    ("charger_overvoltage", "trip_over_voltage"),
    ("load_overcurrent", "trip_over_current"),
    ("hot_group", "trip_over_temperature"),
])
def test_dangerous_faults_abort_the_test(name, trip):
    report = run(fault=name)
    assert report.aborted and trip in report.anomalies


@pytest.mark.parametrize("series, parallel", [(4, 2), (7, 1), (14, 8), (16, 4)])
def test_other_pack_sizes(series, parallel):
    report = run(series=series, parallel=parallel)
    assert report.anomalies == {}
    assert report.ah_out > 0.9 * 3.0 * parallel


def test_a_setting_the_instrument_refuses_stops_the_run():
    with pytest.raises(RuntimeError, match="out of range"):
        run(series=20)  # 84 V is more than the mock supply can give


def test_wrong_starting_guess_is_corrected_by_the_first_long_rest():
    script = [Step("rest", max_s=900)]
    report = run(script=script, soc_guess=0.8)
    assert report.soc_error_max > 0.25
    assert report.soc_error_end < 0.01


def test_a_charge_that_never_ends_is_a_timeout():
    script = [Step("charge", max_s=60, amps=6.0, volts=54.6, stop=0.6)]
    assert "timeout" in run(script=script).anomalies


def test_command_line_exit_codes(tmp_path):
    log = tmp_path / "log.csv"
    assert main(["run", "--csv", str(log)]) == 0
    assert log.read_text().startswith("time_s,step,pack_v")
    assert main(["run", "--fault", "smbus_bit_error"]) == 1
    assert main(["faults"]) == 0


def test_console_takes_scpi_commands(monkeypatch, capsys):
    lines = iter(["psu *IDN?", "load CURR 35", "load INP ON", "step 2", "scope MEAS:VAV? CHAN9",
                  "step soon", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    assert main(["console"]) == 0
    out = capsys.readouterr().out
    assert "PACKLAB,MOCK-PSU" in out
    assert "trip: over_current at 1 s" in out
    assert "no reply" in out


def broken(monkeypatch, apply, **kwargs):
    """Run with a fault that is not in the table."""
    monkeypatch.setitem(FAULTS, "extra", Fault(apply, "", ""))
    return run(fault="extra", **kwargs)


@pytest.mark.parametrize("supply_error_v, load_error_a, expect", [
    (-20.0, 0.0, "charger_current"),  # the supply delivers nothing
    (-1.5, 0.0, "charger_current"),   # the supply stops well short of its setting
    (0.0, -6.0, "load_current"),      # the load draws half of what was asked
])
def test_equipment_that_does_too_little_fails_the_run(monkeypatch, supply_error_v,
                                                      load_error_a, expect):
    def apply(bench):
        bench.psu.volt_error, bench.load.amp_error = supply_error_v, load_error_a

    report = broken(monkeypatch, apply)
    assert expect in report.anomalies
    assert report.anomalies[expect][0] > 300


def test_a_sensor_that_reads_nan_fails_the_run_and_does_not_crash(monkeypatch):
    report = broken(monkeypatch, lambda b: b.stuck_cells.update({0: float("nan")}))
    assert "bad_reading" in report.anomalies
    assert report.aborted


def test_documented_healthy_margins_are_not_below_what_one_run_reaches():
    text = (Path(__file__).resolve().parent.parent / "docs" / "EXPLAIN.md").read_text("utf-8")
    documented = re.search(r"sum mismatch ([\d.]+) V.*current mismatch ([\d.]+) A", text)
    worst = run(seed=0).worst
    assert round(worst["sum_mismatch"], 3) <= float(documented[1])
    assert round(worst["current_mismatch"], 3) <= float(documented[2])
