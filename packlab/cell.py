"""A very simple lithium-ion cell model.

terminal voltage = open circuit voltage + current * R0 + voltage on one RC pair

Current is positive when charging and negative when discharging.
All numbers are typical round values. They are not from a datasheet or a measurement.
"""
import math
from dataclasses import dataclass, replace

# (state of charge 0..1, open circuit voltage). A made-up curve with a typical shape.
OCV_TABLE = [
    (0.00, 3.00), (0.05, 3.30), (0.10, 3.45), (0.20, 3.55), (0.30, 3.62), (0.40, 3.68),
    (0.50, 3.74), (0.60, 3.82), (0.70, 3.90), (0.80, 3.98), (0.90, 4.08), (1.00, 4.20),
]


def interpolate(points, x):
    """Straight lines between table points. Past either end, keep the last slope."""
    i = 1
    while i < len(points) - 1 and x > points[i][0]:
        i += 1
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def ocv_from_soc(soc):
    return interpolate(OCV_TABLE, soc)


def soc_from_ocv(volts, table=OCV_TABLE):
    """The same table read backwards. Works because voltage only ever rises with SoC."""
    return interpolate([(v, s) for s, v in table], volts)


@dataclass
class CellParams:
    capacity_ah: float = 3.0
    r0_ohm: float = 0.025         # instant voltage step
    r1_ohm: float = 0.015         # slow part
    c1_farad: float = 2000.0      # r1 * c1 = 30 s time constant
    heat_capacity: float = 45.0   # joules per kelvin
    thermal_res: float = 12.0     # kelvin per watt to the room
    ocv: tuple = tuple(OCV_TABLE)  # resting voltage against state of charge


def parallel_group(cell, n):
    """n equal cells in parallel act like one big cell."""
    return replace(
        cell,
        capacity_ah=cell.capacity_ah * n,
        r0_ohm=cell.r0_ohm / n,
        r1_ohm=cell.r1_ohm / n,
        c1_farad=cell.c1_farad * n,
        heat_capacity=cell.heat_capacity * n,
        thermal_res=cell.thermal_res / n,
    )


class Cell:
    def __init__(self, params, soc, ambient_c=25.0):
        self.p = params
        self.soc = soc
        self.v_rc = 0.0
        self.temp_c = ambient_c
        self.ambient_c = ambient_c
        self.leak_a = 0.0        # fault: current lost inside the cell
        self.bleed_a = 0.0       # current taken by the balancing resistor
        self.extra_heat_w = 0.0  # fault: for example a bad connection next to it

    def source_voltage(self):
        """Voltage before the instant R0 step."""
        return interpolate(self.p.ocv, self.soc) + self.v_rc

    def voltage(self, current):
        return self.source_voltage() + current * self.p.r0_ohm

    def step(self, current, dt):
        p = self.p
        self.soc += (current - self.leak_a - self.bleed_a) * dt / (p.capacity_ah * 3600)
        # RC pair: exact answer for a constant current over dt.
        decay = math.exp(-dt / (p.r1_ohm * p.c1_farad))
        self.v_rc = self.v_rc * decay + current * p.r1_ohm * (1 - decay)
        heat = current ** 2 * p.r0_ohm + self.v_rc ** 2 / p.r1_ohm + self.extra_heat_w
        cooling = (self.temp_c - self.ambient_c) / p.thermal_res
        self.temp_c += (heat - cooling) * dt / p.heat_capacity
