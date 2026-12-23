import pytest

from packlab import smbus


def test_crc8_matches_the_published_check_value():
    assert smbus.crc8(b"123456789") == 0xF4


@pytest.fixture
def gauge():
    g = smbus.MockGauge()
    g.update(volts=48.1, amps=-12.5, temp_c=25.0, soc=0.5, tripped=["under_voltage"])
    return g


def test_host_reads_back_what_the_gauge_holds(gauge):
    assert smbus.read_word(gauge, smbus.VOLTAGE) == 48100
    assert smbus.to_signed(smbus.read_word(gauge, smbus.CURRENT)) == -12500
    assert smbus.read_word(gauge, smbus.TEMPERATURE) / 10 - 273.15 == pytest.approx(25, abs=0.1)
    assert smbus.read_word(gauge, smbus.RELATIVE_SOC) == 50
    assert smbus.read_word(gauge, smbus.BATTERY_STATUS) == 0x0800 | smbus.DISCHARGING


def test_large_current_is_clamped_to_16_bits(gauge):
    gauge.update(volts=48.0, amps=-40.0, temp_c=25.0, soc=0.5, tripped=[])
    assert smbus.to_signed(smbus.read_word(gauge, smbus.CURRENT)) == -32768


def test_a_flipped_bit_is_rejected(gauge):
    gauge.flip_bit = True
    with pytest.raises(smbus.PecError):
        smbus.read_word(gauge, smbus.VOLTAGE)
