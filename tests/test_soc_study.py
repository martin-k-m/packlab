"""The comparison is only as good as its setup, so the setup is checked too."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_study  # noqa: E402

from packlab.bench import Bench  # noqa: E402
from packlab.cell import Cell, CellParams  # noqa: E402
from packlab.pack import Pack  # noqa: E402
from packlab.soc import SocEstimator  # noqa: E402


def test_tuning_runs_are_never_reported():
    assert not set(soc_study.TUNE_SEEDS) & set(soc_study.REPORT_SEEDS)


def test_same_seed_gives_the_same_run():
    assert soc_study.simulate("expected", "drive", 3) == soc_study.simulate("expected", "drive", 3)


def test_the_two_starting_guesses():
    _, guesses, record = soc_study.simulate("expected", "cycle", 1)
    assert guesses["right start"] == pytest.approx(record[0][2], abs=0.001)
    assert abs(guesses["wrong start"] - guesses["right start"]) > 0.01


def test_old_pack_swings_further_on_the_same_current():
    def swing(case):
        truth = [soc for _, _, soc in soc_study.simulate(case, "cycle", 2)[2]]
        return max(truth) - min(truth)

    assert swing("old pack") > 1.2 * swing("expected")


def test_the_estimators_never_see_the_perturbed_cell():
    for case in soc_study.CASES:
        model = soc_study.simulate(case, "shallow", 0)[0]
        assert model.capacity_ah == soc_study.MODEL.capacity_ah
        assert model.r0_ohm == soc_study.MODEL.r0_ohm
        assert model.ocv == (soc_study.FLAT_TABLE if case == "flat curve" else soc_study.MODEL.ocv)


@pytest.mark.parametrize("table", [soc_study.FLAT_TABLE, soc_study.MODEL.ocv])
def test_the_true_curve_always_rises(table):
    curve = soc_study.true_curve(table, -0.05, [0.02 if i % 2 else -0.02 for i in range(20)])
    volts = [v for _, v in curve]
    assert all(a < b for a, b in zip(volts, volts[1:]))


def test_a_cell_and_the_rest_gauge_can_use_another_curve():
    cell = Cell(CellParams(ocv=soc_study.FLAT_TABLE), soc=0.5)
    assert cell.voltage(0.0) == pytest.approx(3.30)
    gauge = SocEstimator(12.0, 0.8, ocv=soc_study.FLAT_TABLE)
    for _ in range(900):
        gauge.update(0.0, 3.30, 1.0)
    assert gauge.soc == pytest.approx(0.5, abs=0.005)


def test_sensor_errors_reach_the_readings():
    bench = Bench(Pack())
    bench.current_offset, bench.current_noise_a = 0.2, 0.0
    bench.voltage_offset_v, bench.voltage_noise_v = 0.005, 0.0
    m = bench.sense()
    assert m.current_a == pytest.approx(0.2)
    true = bench.pack.cell_voltages(0.0)
    assert [a - b for a, b in zip(m.cell_v, true)] == pytest.approx([0.005] * 13)
