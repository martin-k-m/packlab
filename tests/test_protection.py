import pytest

from packlab.protection import OK, PENDING, TRIPPED, Measurement, Protector


def reading(cell_v=3.7, current=0.0, temp=25.0, odd_cell=None, odd_temp=None):
    cells = [cell_v] * 13
    temps = [temp] * 13
    if odd_cell is not None:
        cells[5] = odd_cell
    if odd_temp is not None:
        temps[5] = odd_temp
    return Measurement(cells, current, temps)


def hold(bms, m, seconds):
    trips = []
    for _ in range(seconds):
        trips += bms.update(m, 1.0)
    return trips


@pytest.mark.parametrize("m, name, charge, discharge", [
    (reading(odd_cell=4.30), "over_voltage", False, True),
    (reading(odd_cell=2.70), "under_voltage", True, False),
    (reading(current=13.0), "over_current", False, False),
    (reading(current=-31.0), "over_current", False, False),
    (reading(odd_temp=61.0), "over_temperature", False, False),
])
def test_each_fault_trips_and_opens_the_right_switch(m, name, charge, discharge):
    bms = Protector()
    assert hold(bms, m, 5) == [name]  # reported once, not every second
    assert bms.tripped() == [name]
    assert (bms.charge_allowed, bms.discharge_allowed) == (charge, discharge)


def test_normal_reading_trips_nothing():
    bms = Protector()
    assert hold(bms, reading(current=6.0), 100) == []
    assert bms.charge_allowed and bms.discharge_allowed


def test_a_one_sample_spike_does_not_trip():
    bms = Protector()
    over_voltage = bms.protections[0]
    bms.update(reading(odd_cell=4.30), 1.0)
    assert over_voltage.state == PENDING
    bms.update(reading(), 1.0)
    assert over_voltage.state == OK


def test_hysteresis_holds_the_trip_until_well_below():
    bms = Protector()
    hold(bms, reading(odd_cell=4.30), 3)
    hold(bms, reading(odd_cell=4.20), 60)  # below 4.25 but not below 4.15
    assert bms.protections[0].state == TRIPPED
    hold(bms, reading(odd_cell=4.10), 3)
    assert bms.protections[0].state == OK


def test_over_current_clears_only_after_30_quiet_seconds():
    bms = Protector()
    hold(bms, reading(current=-40.0), 2)
    hold(bms, reading(current=0.0), 29)
    assert not bms.discharge_allowed
    hold(bms, reading(current=0.0), 1)
    assert bms.discharge_allowed


def test_over_and_under_voltage_together_block_both():
    """A badly unbalanced pack. One state for the whole pack would get this wrong."""
    bms = Protector()
    cells = [3.7] * 13
    cells[0], cells[1] = 4.30, 2.70
    hold(bms, Measurement(cells, 0.0, [25.0] * 13), 3)
    assert not bms.charge_allowed and not bms.discharge_allowed


NAN = float("nan")


@pytest.mark.parametrize("m", [
    Measurement([NAN] + [3.7] * 4 + [4.50] + [3.7] * 7, 0.0, [25.0] * 13),  # hid this 4.50 V
    Measurement([3.7] * 13, NAN, [25.0] * 13),
    Measurement([3.7] * 13, 0.0, [NAN] + [90.0] + [25.0] * 11),             # hid this 90 C
], ids=["cell", "current", "temperature"])
def test_a_reading_that_is_not_a_number_opens_the_charge_switch(m):
    bms = Protector()
    hold(bms, m, 3)
    assert not bms.charge_allowed
