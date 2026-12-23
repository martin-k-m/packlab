"""State of charge with an extended Kalman filter: two states, one update function.

Two states: soc (0..1) and v_rc, the voltage on the slow RC pair.

  predict   soc  += I * dt / (3600 * capacity)          count the charge
            v_rc  = a * v_rc + (1 - a) * R1 * I          a = exp(-dt / (R1 * C1))
            P     = F P F' + Q                           F = diag(1, a)
  measure   v     = OCV(soc) + v_rc + R0 * I             what the voltage should be
            H     = [dOCV/dsoc, 1]                       how v moves with each state
  correct   K     = P H' / (H P H' + r)
            state += K * (measured v - v)
            P     -= K * (H P)

P is symmetric, so three numbers hold it: p11 (soc), p12, p22 (v_rc).
"""
import math

from .cell import interpolate

# Q_SOC and R_V2 were picked by scripts/soc_tune.py on runs that are never reported.
Q_SOC = 1e-8      # how fast to stop trusting the count, per second
Q_RC = 1e-6       # the same for v_rc, V^2 per second
R_V2 = 1e-2       # variance given to the voltage, V^2. Far above sensor noise on
                  # purpose: it also stands for everything wrong in the model.
P_SOC = 0.1 ** 2  # the starting guess may be about 10 points wrong
P_RC = 0.01 ** 2


def ocv_slope(table, soc):
    """Volts per unit of state of charge, for the table segment that holds `soc`."""
    i = 1
    while i < len(table) - 1 and soc > table[i][0]:
        i += 1
    (x0, y0), (x1, y1) = table[i - 1], table[i]
    return (y1 - y0) / (x1 - x0)


class SocEkf:
    def __init__(self, model, soc, q_soc=Q_SOC, r=R_V2):
        """`model` is the CellParams of one series group, as the filter believes them."""
        self.model, self.q_soc, self.r = model, q_soc, r
        self.soc, self.v_rc = soc, 0.0
        self.p11, self.p12, self.p22 = P_SOC, 0.0, P_RC

    def update(self, current_a, cell_v, dt):
        """One step. Current is positive when charging. cell_v is the mean group voltage."""
        m = self.model
        # Predict.
        a = math.exp(-dt / (m.r1_ohm * m.c1_farad))
        self.soc += current_a * dt / (m.capacity_ah * 3600)
        self.v_rc = a * self.v_rc + (1 - a) * m.r1_ohm * current_a
        self.p11 += self.q_soc * dt
        self.p12 *= a
        self.p22 = a * a * self.p22 + Q_RC * dt
        # Measure.
        predicted = interpolate(m.ocv, self.soc) + self.v_rc + m.r0_ohm * current_a
        h = ocv_slope(m.ocv, self.soc)    # H = [h, 1]
        g1 = self.p11 * h + self.p12      # P H'
        g2 = self.p12 * h + self.p22
        s = h * g1 + g2 + self.r          # H P H' + r
        # Correct.
        error = cell_v - predicted
        self.soc += g1 / s * error        # K = [g1 / s, g2 / s]
        self.v_rc += g2 / s * error
        self.p11 -= g1 * g1 / s
        self.p12 -= g1 * g2 / s
        self.p22 -= g2 * g2 / s
        self.soc = min(1.0, max(0.0, self.soc))
        return self.soc

    def sigma(self):
        """The filter's own guess of its state of charge error, one standard deviation."""
        return math.sqrt(max(self.p11, 0.0))
