"""The simulated bench: pack, protection, gauge and instruments wired together."""
import random

from .instruments import ElectronicLoad, PowerSupply, Scope
from .protection import Limits, Measurement, Protector
from .smbus import MockGauge


class Bench:
    def __init__(self, pack, seed=0, balancer=None):
        self.pack = pack
        self.balancer = balancer  # None: no balancing
        self.rng = random.Random(seed + 1000)  # measurement noise
        # Current limits follow the pack size: 1C charge, 2.5C discharge.
        self.bms = Protector(Limits(charge_max_a=pack.capacity_ah,
                                    discharge_max_a=2.5 * pack.capacity_ah))
        self.gauge = MockGauge()
        self.current = 0.0  # true current, positive = charging
        self.time_s = 0.0
        self.stuck_cells = {}      # fault: {index: volts the sensor is stuck at}
        self.current_offset = 0.0  # fault: BMS current sensor reads high
        self.current_noise_a = 0.02   # BMS sensor noise, one standard deviation
        self.voltage_noise_v = 0.002  # different for every cell reading
        self.voltage_offset_v = 0.0   # same on every cell, like a reference error
        self.psu = PowerSupply(self)
        self.load = ElectronicLoad(self)
        self.scope = Scope(self)

    def terminal_v(self):
        return self.pack.voltage(self.current)

    def sense(self):
        """The BMS's own sensors, with noise and any sensor faults."""
        cells = [v + self.voltage_offset_v + self.rng.gauss(0, self.voltage_noise_v)
                 for v in self.pack.cell_voltages(self.current)]
        for index, volts in self.stuck_cells.items():
            cells[index] = volts
        current = self.current + self.current_offset + self.rng.gauss(0, self.current_noise_a)
        temps = [g.temp_c + self.rng.gauss(0, 0.2) for g in self.pack.groups]
        return Measurement(cells, current, temps)

    def tick(self, dt=1.0):
        """Advance time. Returns (measurement, protections that just tripped)."""
        current = self.psu.current_into(self.pack) - self.load.current_out()
        # An open switch blocks one direction only.
        if current > 0 and not self.bms.charge_allowed:
            current = 0.0
        if current < 0 and not self.bms.discharge_allowed:
            current = 0.0
        self.current = current
        self.pack.step(current, dt)
        self.time_s += dt
        m = self.sense()
        if self.balancer:  # the switches it picks act from the next step
            for group, amps in zip(self.pack.groups, self.balancer.update(m)):
                group.bleed_a = amps
        return m, self.bms.update(m, dt)
