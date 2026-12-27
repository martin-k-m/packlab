"""Pack protection. Each protection is its own small state machine:

    OK --bad--> PENDING --still bad after trip_delay--> TRIPPED
    PENDING --good again--> OK
    TRIPPED --good for clear_delay--> OK

The charge switch and the discharge switch are closed only if no tripped protection
blocks them. Separate machines mean two faults at once are handled correctly.
"""
from dataclasses import dataclass

OK, PENDING, TRIPPED = "OK", "PENDING", "TRIPPED"


@dataclass
class Measurement:
    """What the battery management system senses. It never sees the true values."""
    cell_v: list
    current_a: float  # positive = charging
    temps_c: list


@dataclass(frozen=True)
class Limits:
    cell_max_v: float = 4.25
    cell_max_clear_v: float = 4.15   # lower than the trip point: hysteresis
    cell_min_v: float = 2.80
    cell_min_clear_v: float = 3.00
    charge_max_a: float = 12.0
    discharge_max_a: float = 30.0
    temp_max_c: float = 60.0
    temp_clear_c: float = 50.0


class Protection:
    def __init__(self, name, is_bad, is_good, trip_delay, clear_delay,
                 blocks_charge, blocks_discharge):
        self.name = name
        self.is_bad, self.is_good = is_bad, is_good
        self.trip_delay, self.clear_delay = trip_delay, clear_delay
        self.blocks_charge, self.blocks_discharge = blocks_charge, blocks_discharge
        self.state = OK
        self.timer = 0.0

    def update(self, m, dt):
        """Advance one time step. Returns True only on the step where it trips."""
        if self.state == TRIPPED:
            self.timer = self.timer + dt if self.is_good(m) else 0.0
            if self.timer >= self.clear_delay:
                self.state, self.timer = OK, 0.0
        elif self.is_bad(m):
            self.state = PENDING
            self.timer += dt
            if self.timer >= self.trip_delay:
                self.state, self.timer = TRIPPED, 0.0
                return True
        else:
            self.state, self.timer = OK, 0.0
        return False


class Protector:
    def __init__(self, lim=Limits()):
        # Each "bad" test reads "not all within the limit". A reading that is not a
        # number is never within it, so a broken sensor opens the switch.
        self.protections = [
            Protection(
                "over_voltage",
                lambda m: not all(v <= lim.cell_max_v for v in m.cell_v),
                lambda m: all(v < lim.cell_max_clear_v for v in m.cell_v),
                trip_delay=2, clear_delay=2, blocks_charge=True, blocks_discharge=False),
            Protection(
                "under_voltage",
                lambda m: not all(v >= lim.cell_min_v for v in m.cell_v),
                lambda m: all(v > lim.cell_min_clear_v for v in m.cell_v),
                trip_delay=2, clear_delay=2, blocks_charge=False, blocks_discharge=True),
            Protection(
                "over_current",
                lambda m: not -lim.discharge_max_a <= m.current_a <= lim.charge_max_a,
                lambda m: abs(m.current_a) < 0.5,
                trip_delay=1, clear_delay=30, blocks_charge=True, blocks_discharge=True),
            Protection(
                "over_temperature",
                lambda m: not all(t <= lim.temp_max_c for t in m.temps_c),
                lambda m: all(t < lim.temp_clear_c for t in m.temps_c),
                trip_delay=2, clear_delay=2, blocks_charge=True, blocks_discharge=True),
        ]

    def update(self, m, dt):
        """Returns the names of the protections that tripped on this step."""
        return [p.name for p in self.protections if p.update(m, dt)]

    def tripped(self):
        return [p.name for p in self.protections if p.state == TRIPPED]

    @property
    def charge_allowed(self):
        return not any(p.state == TRIPPED and p.blocks_charge for p in self.protections)

    @property
    def discharge_allowed(self):
        return not any(p.state == TRIPPED and p.blocks_discharge for p in self.protections)
