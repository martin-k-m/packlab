import pytest

from packlab.bench import Bench
from packlab.pack import Pack


@pytest.fixture
def bench():
    return Bench(Pack())


def test_identify_and_read_back(bench):
    assert bench.psu.query("*IDN?") == "PACKLAB,MOCK-PSU,0,1.0"
    bench.psu.write("VOLT 54.6")
    assert float(bench.psu.query("VOLT?")) == 54.6
    assert bench.psu.query("OUTP?") == "0"


def test_wrong_command_goes_to_the_error_queue(bench):
    bench.load.write("VOLTS 5")
    assert bench.load.query("SYST:ERR?").startswith("-113")
    assert bench.load.query("SYST:ERR?") == '0,"No error"'


@pytest.mark.parametrize("bad", ["CURR 500", "CURR -1", "CURR lots", "CURR nan"])
def test_bad_setting_is_refused_and_old_value_kept(bench, bad):
    bench.psu.write("CURR 6")
    bench.psu.write(bad)
    assert float(bench.psu.query("CURR?")) == 6.0
    assert bench.psu.query("SYST:ERR?").startswith("-222")


def test_unknown_query_raises(bench):
    with pytest.raises(ValueError):
        bench.scope.query("MEAS:VAV? CHAN9")


def test_supply_charges_at_constant_current_then_constant_voltage(bench):
    for command in ("VOLT 54.6", "CURR 6", "OUTP ON"):
        bench.psu.write(command)
    bench.tick()
    assert float(bench.psu.query("MEAS:CURR?")) == 6.0
    for _ in range(2 * 3600):
        bench.tick()
    assert float(bench.psu.query("MEAS:CURR?")) < 1.0
    assert float(bench.psu.query("MEAS:VOLT?")) == pytest.approx(54.6, abs=0.05)


def test_load_and_scope_agree(bench):
    bench.load.write("CURR 12")
    bench.load.write("INP ON")
    bench.tick()
    assert float(bench.load.query("MEAS:CURR?")) == 12.0
    shunt_v = float(bench.scope.query("MEAS:VAV? CHAN2"))
    assert shunt_v / 0.001 == pytest.approx(-12.0, abs=0.1)


def test_tripped_protection_stops_the_current(bench):
    bench.load.write("CURR 35")  # over the 30 A limit
    bench.load.write("INP ON")
    _, trips = bench.tick()
    assert trips == ["over_current"]
    bench.tick()
    assert bench.current == 0.0
