"""State of charge: coulomb counting, corrected from voltage when the pack is resting."""
from .cell import OCV_TABLE, soc_from_ocv


class SocEstimator:
    def __init__(self, capacity_ah, soc, rest_current_a=0.2, rest_time_s=180, gain=0.01,
                 ocv=OCV_TABLE):
        self.ocv = ocv
        self.capacity_ah = capacity_ah
        self.soc = soc
        self.rest_current_a = rest_current_a
        self.rest_time_s = rest_time_s  # 6 RC time constants, so the voltage has settled
        self.gain = gain                # share of the gap closed per second at rest
        self.rested_s = 0.0

    def update(self, current_a, cell_v_mean, dt):
        # 1. Count charge. Accurate over short times, but sensor error adds up.
        self.soc += current_a * dt / (self.capacity_ah * 3600)
        # 2. Voltage only tells us SoC after a rest: under load it includes I*R.
        self.rested_s = self.rested_s + dt if abs(current_a) < self.rest_current_a else 0.0
        if self.rested_s >= self.rest_time_s:
            target = soc_from_ocv(cell_v_mean, self.ocv)
            self.soc += min(1.0, self.gain * dt) * (target - self.soc)
        self.soc = min(1.0, max(0.0, self.soc))
        return self.soc
