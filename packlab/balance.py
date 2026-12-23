"""Passive cell balancing: a resistor and a switch across each series group.

Closing a switch bleeds a little charge out of that group as heat. It can only
take charge out. It never moves charge into a low group.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class BalanceRule:
    """All chosen round values. None of them is from a datasheet or a measurement."""
    bleed_a: float = 0.1         # about 40 ohm across a 4 V group, 0.4 W of heat
    start_v: float = 0.010       # start when this far above the lowest group
    stop_v: float = 0.005        # stop when back within this: hysteresis
    floor_v: float = 3.00        # never bleed a group that reads this low
    temp_max_c: float = 45.0     # no bleeding while anything reads hotter
    rest_current_a: float = 0.2  # a discharge larger than this stops all bleeding


class Balancer:
    def __init__(self, rule=BalanceRule()):
        self.rule = rule
        self.on = []  # one switch per group

    def update(self, m):
        """Decide the switches from the BMS readings. Returns bleed amps per group."""
        rule = self.rule
        if not self.on:
            self.on = [False] * len(m.cell_v)
        lowest = min(m.cell_v)
        discharging = m.current_a < -rule.rest_current_a
        hot = max(m.temps_c) > rule.temp_max_c
        for i, volts in enumerate(m.cell_v):
            needed = rule.stop_v if self.on[i] else rule.start_v
            self.on[i] = (not discharging and not hot
                          and volts > rule.floor_v
                          and volts - lowest > needed)
        return [rule.bleed_a if on else 0.0 for on in self.on]
