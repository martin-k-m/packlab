"""Mock bench instruments that take SCPI-style text commands.

`write` sends a command, `query` asks a question (ends in "?"), the same split a
real VISA library has. Only the few commands the tests need exist, and only in
short form. A wrong command goes into an error queue read with SYST:ERR?.
"""

SHUNT_OHM = 0.001  # the scope reads current as the voltage across this resistor


class Instrument:
    idn = "PACKLAB,MOCK,0,1.0"

    def __init__(self, bench):
        self.bench = bench
        self.errors = []
        self.reset()

    def reset(self):
        pass

    def write(self, line):
        header, _, arg = line.strip().partition(" ")
        if header.upper() == "*RST":
            self.reset()
        elif not self.command(header.upper(), arg.strip()):
            self.errors.append(f'-113,"Undefined header: {line}"')

    def query(self, line):
        header, _, arg = line.strip().partition(" ")
        header = header.upper()
        if header == "*IDN?":
            return self.idn
        if header == "SYST:ERR?":
            return self.errors.pop(0) if self.errors else '0,"No error"'
        reply = self.answer(header, arg.strip().upper())
        if reply is None:
            raise ValueError(f"no reply to {line!r}")  # a real one would time out
        return reply if isinstance(reply, str) else f"{reply:.6f}"

    def command(self, header, arg):
        return False

    def answer(self, header, arg):
        return None

    def number(self, arg, low, high, old):
        """Parse a setting. Keep the old value if it is not a number in range."""
        try:
            value = float(arg)
        except ValueError:
            value = None
        if value is None or not low <= value <= high:
            self.errors.append(f'-222,"Data out of range: {arg}"')
            return old
        return value


class PowerSupply(Instrument):
    idn = "PACKLAB,MOCK-PSU,0,1.0"

    def reset(self):
        self.volts, self.amps, self.on = 0.0, 0.0, False
        self.volt_error = 0.0  # fault: the output is not what was asked for

    def command(self, header, arg):
        if header == "VOLT":
            self.volts = self.number(arg, 0, 80, self.volts)
        elif header == "CURR":
            self.amps = self.number(arg, 0, 40, self.amps)
        elif header == "OUTP" and arg.upper() in ("ON", "OFF"):
            self.on = arg.upper() == "ON"
        else:
            return False
        return True

    def answer(self, header, arg):
        if header == "VOLT?":
            return self.volts
        if header == "CURR?":
            return self.amps
        if header == "OUTP?":
            return "1" if self.on else "0"
        if header == "MEAS:VOLT?":
            return self.bench.terminal_v()
        if header == "MEAS:CURR?":
            return max(self.bench.current, 0.0) if self.on else 0.0
        return None

    def current_into(self, pack):
        """Constant current until the voltage limit, then constant voltage (CC-CV)."""
        if not self.on:
            return 0.0
        wanted = (self.volts + self.volt_error - pack.source_voltage()) / pack.resistance()
        return min(max(wanted, 0.0), self.amps)  # a supply cannot sink current


class ElectronicLoad(Instrument):
    idn = "PACKLAB,MOCK-LOAD,0,1.0"

    def reset(self):
        self.amps, self.on = 0.0, False
        self.amp_error = 0.0  # fault: draws more than asked for

    def command(self, header, arg):
        if header == "CURR":
            self.amps = self.number(arg, 0, 40, self.amps)
        elif header == "INP" and arg.upper() in ("ON", "OFF"):
            self.on = arg.upper() == "ON"
        else:
            return False
        return True

    def answer(self, header, arg):
        if header == "CURR?":
            return self.amps
        if header == "INP?":
            return "1" if self.on else "0"
        if header == "MEAS:VOLT?":
            return self.bench.terminal_v()
        if header == "MEAS:CURR?":
            return max(-self.bench.current, 0.0) if self.on else 0.0
        return None

    def current_out(self):
        return self.amps + self.amp_error if self.on else 0.0


class Scope(Instrument):
    """CHAN1 is across the pack terminals. CHAN2 is across the shunt."""
    idn = "PACKLAB,MOCK-SCOPE,0,1.0"

    def answer(self, header, arg):
        if header == "MEAS:VAV?" and arg == "CHAN1":
            return self.bench.terminal_v() + self.bench.rng.gauss(0, 0.01)
        if header == "MEAS:VAV?" and arg == "CHAN2":
            return self.bench.current * SHUNT_OHM + self.bench.rng.gauss(0, 20e-6)
        return None
