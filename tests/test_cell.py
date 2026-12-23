import pytest

from packlab.cell import Cell, CellParams, ocv_from_soc, parallel_group, soc_from_ocv
from packlab.pack import Pack


@pytest.mark.parametrize("soc", [0.0, 0.07, 0.5, 0.93, 1.0])
def test_ocv_table_reads_both_ways(soc):
    assert soc_from_ocv(ocv_from_soc(soc)) == pytest.approx(soc)


def test_ocv_keeps_rising_past_full():
    assert ocv_from_soc(1.05) > ocv_from_soc(1.0)


def test_one_hour_at_one_amp_adds_one_amp_hour():
    cell = Cell(CellParams(capacity_ah=2.0), soc=0.2)
    for _ in range(3600):
        cell.step(1.0, 1.0)
    assert cell.soc == pytest.approx(0.7)


def test_voltage_steps_with_current_then_relaxes():
    cell = Cell(CellParams(), soc=0.5)
    rest = cell.voltage(0)
    assert cell.voltage(2.0) == pytest.approx(rest + 2.0 * 0.025)
    for _ in range(300):
        cell.step(-2.0, 1.0)
    sagged = cell.v_rc
    assert sagged == pytest.approx(-2.0 * 0.015, rel=0.01)
    for _ in range(300):
        cell.step(0.0, 1.0)
    assert abs(cell.v_rc) < abs(sagged) / 1000


def test_four_in_parallel():
    group = parallel_group(CellParams(), 4)
    assert group.capacity_ah == 12.0
    assert group.r0_ohm == pytest.approx(0.025 / 4)


def test_default_pack_is_13s4p():
    pack = Pack()
    assert len(pack.groups) == 13
    assert pack.capacity_ah == 12.0
    assert pack.voltage(0) == pytest.approx(13 * 3.74, abs=0.2)
