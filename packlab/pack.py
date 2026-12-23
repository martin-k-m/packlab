"""A series pack: `series` groups in a row, each group made of `parallel` cells."""
import random
from dataclasses import replace

from .cell import Cell, CellParams, parallel_group


class Pack:
    def __init__(self, series=13, parallel=4, soc=0.5, seed=0):
        rng = random.Random(seed)
        group = parallel_group(CellParams(), parallel)
        self.capacity_ah = group.capacity_ah  # nominal, what the gauge is told
        self.groups = []
        for _ in range(series):
            # Real cells are never identical, so give each group a small spread.
            params = replace(
                group,
                capacity_ah=group.capacity_ah * rng.uniform(0.997, 1.003),
                r0_ohm=group.r0_ohm * rng.uniform(0.95, 1.05),
            )
            self.groups.append(Cell(params, soc + rng.uniform(-0.002, 0.002)))

    def source_voltage(self):
        return sum(g.source_voltage() for g in self.groups)

    def resistance(self):
        return sum(g.p.r0_ohm for g in self.groups)

    def cell_voltages(self, current):
        return [g.voltage(current) for g in self.groups]

    def voltage(self, current):
        return sum(self.cell_voltages(current))

    def mean_soc(self):
        return sum(g.soc for g in self.groups) / len(self.groups)

    def step(self, current, dt):
        # Series connection: every group carries the same current.
        for g in self.groups:
            g.step(current, dt)
