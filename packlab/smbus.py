"""A mock fuel gauge that answers SMBus "read word" with a PEC byte.

The command numbers follow the public Smart Battery Data Specification. This is
only the bytes: there is no clock, no ACK/NACK and no real bus.
"""

ADDRESS = 0x0B  # 7 bit address of a smart battery
TEMPERATURE = 0x08     # units of 0.1 K
VOLTAGE = 0x09         # mV
CURRENT = 0x0A         # mA, signed, positive = charging
RELATIVE_SOC = 0x0D    # percent
BATTERY_STATUS = 0x16  # bit flags

# BatteryStatus bits for each protection.
STATUS_BITS = {
    "over_voltage": 0x4000,      # terminate charge alarm
    "under_voltage": 0x0800,     # terminate discharge alarm
    "over_current": 0x4800,      # both
    "over_temperature": 0x1000,  # over temperature alarm
}
DISCHARGING = 0x0040


class PecError(Exception):
    pass


def crc8(data):
    """The SMBus packet error code: CRC-8 with polynomial x^8 + x^2 + x + 1."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07 if crc & 0x80 else crc << 1) & 0xFF
    return crc


def frame(command, low, high):
    """Every byte the PEC covers, in the order they go over the wire."""
    return bytes([ADDRESS << 1, command, (ADDRESS << 1) | 1, low, high])


class MockGauge:
    def __init__(self):
        self.registers = {}
        self.flip_bit = False  # fault: one data bit is corrupted on the way back

    def update(self, volts, amps, temp_c, soc, tripped):
        status = DISCHARGING if amps <= 0 else 0
        for name in tripped:
            status |= STATUS_BITS[name]
        self.registers = {
            TEMPERATURE: round((temp_c + 273.15) * 10),
            # 16 bits unsigned only reaches 65.5 V (16 groups is more), so clamp.
            VOLTAGE: max(0, min(65535, round(volts * 1000))),
            # 16 bits signed only reaches about 32 A, so clamp.
            CURRENT: max(-32768, min(32767, round(amps * 1000))) & 0xFFFF,
            RELATIVE_SOC: round(soc * 100),
            BATTERY_STATUS: status,
        }

    def transfer(self, command):
        """The device side: low byte, high byte, PEC."""
        low, high = self.registers[command].to_bytes(2, "little")
        pec = crc8(frame(command, low, high))
        if self.flip_bit:
            low ^= 0x04
        return bytes([low, high, pec])


def read_word(gauge, command):
    """The host side: read, check the PEC, then use the value."""
    low, high, pec = gauge.transfer(command)
    if crc8(frame(command, low, high)) != pec:
        raise PecError(f"bad PEC on command 0x{command:02X}")
    return low | (high << 8)


def to_signed(word):
    return word - 0x10000 if word & 0x8000 else word
