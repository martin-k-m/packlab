import pytest

from packlab.balance import BalanceRule, Balancer
from packlab.bench import Bench
from packlab.cell import soc_from_ocv
from packlab.pack import Pack
from packlab.protection import Limits, Measurement


def reading(odd=3.90, others=3.90, current=0.0, temp=25.0):
    cells = [others] * 13
    cells[5] = odd
    return Measurement(cells, current, [temp] * 13)


def bled(balancer, m):
    return [i for i, amps in enumerate(balancer.update(m)) if amps]


def test_only_the_high_group_is_bled_at_the_chosen_current():
    amps = Balancer().update(reading(odd=3.92))
    assert amps == [0.0] * 5 + [0.1] + [0.0] * 7


def test_hysteresis():
    balancer = Balancer()
    assert bled(balancer, reading(odd=3.908)) == []   # 8 mV: not enough to start
    assert bled(balancer, reading(odd=3.912)) == [5]  # 12 mV: starts
    assert bled(balancer, reading(odd=3.908)) == [5]  # 8 mV: carries on
    assert bled(balancer, reading(odd=3.904)) == []   # 4 mV: stops


@pytest.mark.parametrize("current, temp, on", [
    (6.0, 25.0, True),     # charging
    (0.0, 25.0, True),     # resting
    (-0.1, 25.0, True),    # sensor noise at rest
    (-12.0, 25.0, False),  # discharging
    (0.0, 46.0, False),    # too hot
])
def test_only_when_charging_or_resting_and_not_hot(current, temp, on):
    m = reading(odd=4.00, current=current, temp=temp)
    assert bled(Balancer(), m) == ([5] if on else [])


def test_a_closed_switch_opens_when_a_discharge_starts():
    balancer = Balancer()
    assert bled(balancer, reading(odd=4.00)) == [5]
    assert bled(balancer, reading(odd=4.00, current=-12.0)) == []


def test_a_group_below_the_floor_is_never_bled():
    assert bled(Balancer(), reading(odd=2.99, others=2.70)) == []


def test_a_resting_pack_gets_level_by_only_taking_charge_out():
    pack = Pack()
    pack.groups[2].soc += 0.03
    start = [g.soc for g in pack.groups]
    bench = Bench(pack, balancer=Balancer())
    for _ in range(5 * 3600):
        bench.tick()
    volts = pack.cell_voltages(0.0)
    assert max(volts) - min(volts) < 0.012
    assert all(g.soc <= before for g, before in zip(pack.groups, start))


def rest_a_nearly_empty_pack(balancer, stuck_cells=(), hours=12):
    """Every group at 3.20 V, group 0 far below. Returns the pack and the lowest
    true voltage any group had while it was being bled."""
    pack = Pack(soc=soc_from_ocv(3.20))
    pack.groups[0].soc = soc_from_ocv(2.50)
    bench = Bench(pack, balancer=balancer)
    bench.stuck_cells.update(stuck_cells)
    lowest = float("inf")
    for _ in range(hours * 3600):
        bench.tick()
        for group in pack.groups:
            if group.bleed_a:
                lowest = min(lowest, group.voltage(bench.current))
    return pack, lowest


def check_safe(balancer):
    _, lowest = rest_a_nearly_empty_pack(balancer)
    assert lowest >= BalanceRule().floor_v - 0.01  # 10 mV: sensor noise
    assert lowest > Limits().cell_min_v


def test_balancing_never_discharges_a_group_below_the_safety_limit():
    check_safe(Balancer())


class ForgotTheFloor(Balancer):
    """A planted bug: bleeds anything above the lowest group, however low it is."""

    def update(self, m):
        lowest = min(m.cell_v)
        return [self.rule.bleed_a if v - lowest > self.rule.start_v else 0.0 for v in m.cell_v]


def test_the_safety_check_catches_a_planted_bug():
    with pytest.raises(AssertionError):
        check_safe(ForgotTheFloor())


def test_known_limit_a_sensor_stuck_high_gets_past_the_floor():
    pack, _ = rest_a_nearly_empty_pack(Balancer(), stuck_cells={4: 3.70})
    assert pack.groups[4].voltage(0.0) < Limits().cell_min_v


def test_a_bench_without_a_balancer_bleeds_nothing():
    pack = Pack()
    pack.groups[2].soc += 0.03
    Bench(pack).tick()
    assert all(g.bleed_a == 0.0 for g in pack.groups)
