import pytest

from packlab.cell import ocv_from_soc
from packlab.soc import SocEstimator


def test_counts_coulombs():
    gauge = SocEstimator(capacity_ah=12.0, soc=0.5)
    for _ in range(1800):
        gauge.update(-6.0, 3.5, 1.0)
    assert gauge.soc == pytest.approx(0.25)


def test_voltage_is_ignored_under_load():
    gauge = SocEstimator(capacity_ah=12.0, soc=0.5)
    for _ in range(600):
        gauge.update(1.0, ocv_from_soc(0.9), 1.0)
    assert gauge.soc == pytest.approx(0.5 + 600 / (12 * 3600))


def test_wrong_start_is_fixed_by_resting():
    gauge = SocEstimator(capacity_ah=12.0, soc=0.8)
    for _ in range(179):
        gauge.update(0.0, ocv_from_soc(0.5), 1.0)
    assert gauge.soc == 0.8  # not rested long enough yet
    for _ in range(600):
        gauge.update(0.0, ocv_from_soc(0.5), 1.0)
    assert gauge.soc == pytest.approx(0.5, abs=0.001)


def test_stays_between_0_and_1():
    gauge = SocEstimator(capacity_ah=1.0, soc=0.99)
    for _ in range(3600):
        gauge.update(5.0, 4.2, 1.0)
    assert gauge.soc == 1.0
