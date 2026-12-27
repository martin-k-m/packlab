"""Automated test runner: run a charge/discharge script, check limits, flag anomalies."""
import math
from dataclasses import dataclass, field

from . import smbus
from .bench import Bench
from .cell import soc_from_ocv
from .instruments import SHUNT_OHM
from .pack import Pack
from .soc import SocEstimator


@dataclass(frozen=True)
class Step:
    kind: str          # "charge", "discharge" or "rest"
    max_s: int         # a charge or discharge that reaches this is a failure
    amps: float = 0.0
    volts: float = 0.0
    stop: float = 0.0  # charge: stop below this current. discharge: below this cell voltage.


def default_script(pack):
    """Charge at 0.5C to 4.2 V per cell, rest, discharge at 1C, rest."""
    c = pack.capacity_ah
    return [
        Step("charge", max_s=4 * 3600, amps=0.5 * c, volts=4.2 * len(pack.groups), stop=c / 20),
        Step("rest", max_s=600),
        Step("discharge", max_s=2 * 3600, amps=c, stop=3.1),
        Step("rest", max_s=600),
    ]


@dataclass(frozen=True)
class CheckLimits:
    """Test limits. Tighter than the protection limits, to warn before a trip."""
    cell_max_v: float = 4.23
    cell_min_v: float = 2.95
    temp_max_c: float = 45.0
    cell_spread_v: float = 0.10
    temp_spread_c: float = 8.0
    sum_error_v: float = 0.15
    current_error_a: float = 0.5
    setpoint_margin_v: float = 0.3
    setpoint_margin_a: float = 0.5


@dataclass(frozen=True)
class Fault:
    apply: object    # function that breaks something on the bench
    expect: str      # the anomaly the runner must raise
    about: str
    at_s: int = 300  # healthy until then


def _group(bench, n):
    return bench.pack.groups[n % len(bench.pack.groups)]


FAULTS = {
    "charger_overvoltage": Fault(
        lambda b: setattr(b.psu, "volt_error", 3.0),
        "charger_voltage", "supply puts out 3 V more than it was set to"),
    "load_overcurrent": Fault(
        lambda b: setattr(b.load, "amp_error", 25.0),
        "load_current", "load draws 25 A more than it was set to"),
    "hot_group": Fault(
        lambda b: setattr(_group(b, 6), "extra_heat_w", 20.0),
        "temp_spread", "20 W of extra heat into one group"),
    "high_resistance": Fault(
        lambda b: setattr(_group(b, 3).p, "r0_ohm", _group(b, 3).p.r0_ohm * 5),
        "cell_spread", "one group has 5x resistance, like a bad weld"),
    "leaky_group": Fault(
        lambda b: setattr(_group(b, 8), "leak_a", 2.0),
        "cell_spread", "one group loses 2 A internally"),
    "stuck_voltage_sensor": Fault(
        lambda b: b.stuck_cells.update({4 % len(b.pack.groups): 3.70}),
        "sum_mismatch", "one cell sensor always reads 3.70 V"),
    "current_sensor_offset": Fault(
        lambda b: setattr(b, "current_offset", 1.5),
        "current_mismatch", "BMS current sensor reads 1.5 A high"),
    "smbus_bit_error": Fault(
        lambda b: setattr(b.gauge, "flip_bit", True),
        "smbus_pec", "a data bit flips on the gauge bus"),
}


@dataclass
class Report:
    anomalies: dict = field(default_factory=dict)  # kind -> (time_s, detail), first time only
    aborted: bool = False
    seconds: float = 0.0
    ah_in: float = 0.0
    ah_out: float = 0.0
    soc_error_max: float = 0.0
    soc_error_end: float = 0.0
    rows: list = field(default_factory=list)  # one log row every 10 s
    worst: dict = field(default_factory=dict)  # largest value seen, against CheckLimits

    def flag(self, kind, time_s, detail):
        self.anomalies.setdefault(kind, (time_s, detail))

    @property
    def passed(self):
        return not self.anomalies


def check(bench, step, m, lim, report):
    """Compare the BMS readings against limits and against the instruments."""
    t = bench.time_s
    # NaN compares as False with everything, so it would pass every limit below.
    if not all(map(math.isfinite, (*m.cell_v, m.current_a, *m.temps_c))):
        report.flag("bad_reading", t, "a sensor reading is not a number")
    pack_v = float(bench.scope.query("MEAS:VAV? CHAN1"))
    amps = float(bench.scope.query("MEAS:VAV? CHAN2")) / SHUNT_OHM
    spread = max(m.cell_v) - min(m.cell_v)
    temp_spread = max(m.temps_c) - min(m.temps_c)
    for name, value in (("cell_high", max(m.cell_v)), ("cell_spread", spread),
                        ("temp_spread", temp_spread),
                        ("sum_mismatch", abs(sum(m.cell_v) - pack_v)),
                        ("current_mismatch", abs(m.current_a - amps))):
        report.worst[name] = max(report.worst.get(name, 0.0), value)

    def limit(kind, bad, value):
        if bad:
            report.flag(kind, t, f"{value:.3f}")

    limit("cell_high", max(m.cell_v) > lim.cell_max_v, max(m.cell_v))
    limit("cell_low", min(m.cell_v) < lim.cell_min_v, min(m.cell_v))
    limit("temp_high", max(m.temps_c) > lim.temp_max_c, max(m.temps_c))
    limit("cell_spread", spread > lim.cell_spread_v, spread)
    limit("temp_spread", temp_spread > lim.temp_spread_c, temp_spread)
    # Two independent measurements of one thing should agree.
    limit("sum_mismatch", abs(sum(m.cell_v) - pack_v) > lim.sum_error_v, sum(m.cell_v) - pack_v)
    limit("current_mismatch", abs(m.current_a - amps) > lim.current_error_a, m.current_a - amps)
    # Did the equipment do what it was told?
    if step.kind == "charge":
        limit("charger_voltage", pack_v > step.volts + lim.setpoint_margin_v, pack_v)
        # Too much current is always wrong. Too little is wrong only while the pack
        # is below the voltage setting: at the setting the current tapers by design.
        below_v = pack_v < step.volts - lim.setpoint_margin_v
        too_little = below_v and amps < step.amps - lim.setpoint_margin_a
        limit("charger_current", amps > step.amps + lim.setpoint_margin_a or too_little, amps)
    if step.kind == "discharge":
        drawn = float(bench.load.query("MEAS:CURR?"))
        limit("load_current", abs(drawn - step.amps) > lim.setpoint_margin_a, drawn)


def poll_gauge(bench, m, soc, report):
    if "bad_reading" in report.anomalies:
        return  # the gauge registers cannot hold a value that is not a number
    bench.gauge.update(sum(m.cell_v), m.current_a, max(m.temps_c), soc, bench.bms.tripped())
    try:
        for command in (smbus.VOLTAGE, smbus.CURRENT, smbus.TEMPERATURE,
                        smbus.RELATIVE_SOC, smbus.BATTERY_STATUS):
            smbus.read_word(bench.gauge, command)
    except smbus.PecError as error:
        report.flag("smbus_pec", bench.time_s, str(error))


def start_step(bench, step):
    bench.psu.write("OUTP OFF")
    bench.load.write("INP OFF")
    if step.kind == "charge":
        bench.psu.write(f"VOLT {step.volts}")
        bench.psu.write(f"CURR {step.amps}")
        bench.psu.write("OUTP ON")
    elif step.kind == "discharge":
        bench.load.write(f"CURR {step.amps}")
        bench.load.write("INP ON")
    # A refused setting is silent unless you ask. Never test with the wrong setup.
    for instrument in (bench.psu, bench.load):
        error = instrument.query("SYST:ERR?")
        if not error.startswith("0,"):
            raise RuntimeError(f"{instrument.idn}: {error}")


def step_done(bench, step, m, elapsed):
    if step.kind == "charge":
        return elapsed > 5 and float(bench.psu.query("MEAS:CURR?")) < step.stop
    if step.kind == "discharge":
        return min(m.cell_v) < step.stop
    return elapsed >= step.max_s


def run(script=None, fault=None, seed=0, series=13, parallel=4, soc=0.5,
        soc_guess=None, limits=CheckLimits()):
    """Run one test and return a Report. `fault` is a name from FAULTS or None."""
    bench = Bench(Pack(series, parallel, soc, seed), seed)
    script = script or default_script(bench.pack)
    pending = FAULTS[fault] if fault else None
    first = bench.sense()
    if soc_guess is None:  # like a real gauge at power-on: look the voltage up
        soc_guess = soc_from_ocv(sum(first.cell_v) / len(first.cell_v))
    estimator = SocEstimator(bench.pack.capacity_ah, soc_guess)
    report = Report()

    for step in script:
        start_step(bench, step)
        for elapsed in range(1, step.max_s + 1):
            if pending and bench.time_s >= pending.at_s:
                pending.apply(bench)
                pending = None
            m, trips = bench.tick(1.0)
            estimate = estimator.update(m.current_a, sum(m.cell_v) / len(m.cell_v), 1.0)
            error = abs(estimate - bench.pack.mean_soc())  # only a simulation knows this
            report.soc_error_max = max(report.soc_error_max, error)
            report.soc_error_end = error
            report.ah_in += max(bench.current, 0.0) / 3600
            report.ah_out += max(-bench.current, 0.0) / 3600

            check(bench, step, m, limits, report)
            if elapsed % 10 == 0:
                poll_gauge(bench, m, estimate, report)
                report.rows.append({
                    "time_s": int(bench.time_s), "step": step.kind,
                    "pack_v": round(sum(m.cell_v), 3), "current_a": round(m.current_a, 3),
                    "min_cell_v": round(min(m.cell_v), 3), "max_cell_v": round(max(m.cell_v), 3),
                    "max_temp_c": round(max(m.temps_c), 2),
                    "soc_est": round(estimate, 4), "soc_true": round(bench.pack.mean_soc(), 4),
                })
            if trips:  # safety first: stop the whole test
                for name in trips:
                    report.flag(f"trip_{name}", bench.time_s, "protection tripped")
                report.aborted = True
                break
            if step_done(bench, step, m, elapsed):
                break
        else:
            if step.kind != "rest":
                report.flag("timeout", bench.time_s, f"{step.kind} did not finish")
        if report.aborted:
            break

    bench.psu.write("OUTP OFF")
    bench.load.write("INP OFF")
    report.seconds = bench.time_s
    return report
