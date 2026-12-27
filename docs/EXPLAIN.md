# packlab, explained

**Built with Claude Code.** Claude wrote the code, tests and this page.

**It is a simulation.** No real cells, BMS boards or bench instruments were used. The cell numbers are typical round values that nobody measured. It is not a model or design of any real pack. 13S4P is just the default size.

## How it works in plain words

**The pack.** 13S4P means 13 groups in series, each group 4 cells in parallel. A group acts like one big cell: 4 times the capacity, a quarter of the resistance (`packlab/cell.py:47`). Every group carries the same current. Each group gets a slightly different capacity and resistance, because real cells differ (`packlab/pack.py:14`).

**One cell.** Its voltage is three things added up: the resting voltage, which depends on how full it is (a lookup table, `packlab/cell.py:12`); an instant step of current times resistance; and a slow part that builds and fades over about 30 seconds (`packlab/cell.py:78`). It also warms up from losses and cools toward room temperature.

**Protection.** Four watchers: over-voltage, under-voltage, over-current, over-temperature. Each is OK, PENDING or TRIPPED (`packlab/protection.py:45`). Over-voltage blocks charging only. Under-voltage blocks discharging only. The other two block both. A reading that is not a number counts as out of limits, so a broken sensor opens the switch.

**State of charge.** Add up current over time (coulomb counting). Errors pile up, so after 3 minutes of rest, look the voltage up in the table and nudge the estimate toward it (`packlab/soc.py:16`). A second method, a Kalman filter, has its own section below.

**Instruments.** A mock power supply, electronic load and scope that take text commands like `VOLT 54.6` or `MEAS:CURR?` (`packlab/instruments.py:11`). The supply charges at constant current, then holds constant voltage.

**Gauge.** A mock fuel gauge answers SMBus "read word" with a check byte (`packlab/smbus.py:43`).

**Test runner.** Charges at 6 A, rests, discharges at 12 A, rests (`packlab/runner.py:22`). Every simulated second it checks limits, checks that the supply and load do what they were set to (too much fails; too little fails for the load, but for the supply only while the pack is more than 0.3 V below the voltage setting, so a supply that dies late in constant voltage still passes), and compares the BMS's readings with the instruments (`packlab/runner.py:107`). If protection trips, it stops the test. Eight faults can be injected 300 s in (`packlab/runner.py:59`).

## Numbers from real runs

Run on a Windows laptop under WSL2 Ubuntu. All are about the simulation only.

- 125 tests passed on Python 3.13.18 and on Python 3.10.22.
- All 8 injected faults were caught in 50 of 50 random packs each, with nothing flagged before the fault started.
- 200 healthy random packs: 0 flagged.
- Closest the 200 healthy runs came to the limits: cell spread 0.047 V (limit 0.10), temperature spread 1.7 C (limit 8), sum mismatch 0.064 V (limit 0.15), current mismatch 0.144 A (limit 0.5), highest cell 4.213 V (limit 4.23), state of charge error 0.25 points. `scripts/sweep.py` prints this line and fails if it no longer matches.
- Smallest faults, 5 packs each:

| Fault | Missed | Caught |
|---|---|---|
| Extra heat in one group | 1 W, 2 W | 4 W and up |
| Resistance of one group | 1.5 times | 2 times and up |
| Internal leak | 0.02 A, 0.05 A | 0.1 A and up |
| Current sensor offset | 0.2 A | 0.4 A in 4 of 5, 0.6 A in 5 of 5 |

The 50-pack and 200 healthy pack runs are `scripts/sweep.py`, which takes about 3 minutes and runs in CI. The smallest-fault table came from a one-off script that is not in the repo.

## Weak points


1. **The gauge knows the exact curve the model uses.** The healthy-run error (0.25 points at most over 200 packs) is far better than a real gauge. It only shows the code is consistent. The Kalman filter comparison below changes the pack's curve on purpose.
2. **A current sensor offset defeats the voltage correction.** With a 1.5 A offset the gauge never sees "no current", so it never decides the pack is resting. It ended 14.5 points wrong. A real gauge zeroes the sensor while the switches are open.
3. **A wrong starting guess lasts until the first rest.** Started at 80% when the truth was 50%, it read 100% at 30 minutes when the truth was 75%.
4. **The limits were chosen knowing the faults,** and the injected faults are large. Small ones are missed (table above).
5. **A stuck sensor can hide a real over-voltage.** Protection trusts its own sensors. Only the test runner notices.
6. **One second time step.** Real short circuit protection is hardware that acts in microseconds. Nothing here models it.
7. **Missing things a real BMS has:** no charging below 0 C, a lower temperature limit for charging than discharging, gentle precharge of an empty pack.
8. **The buses and instruments are shallow.** No I2C clock or ACK, no VISA, no timeouts, short SCPI forms only. The gauge is filled from the same BMS values, and the test runner checks only the check byte of what it reads back.
9. **Protection switches back on by itself.** There is no latch that waits for the load or charger to be removed. A load left on is connected again and again. In a 30 minute run, 29 A on a pack at 8 % tripped under-voltage 6 times, and 35 A tripped over-current 59 times.
10. **The test runner does not measure capacity.** A pack whose groups have all lost capacity evenly passes.
11. **A fault is injected at 300 s.** A custom script shorter than that never gets the fault, and the run can still pass.

## Balancing

Simulation only. No real resistor, switch or cell.

**In plain words.** The 13 groups are in series, so the same current goes through all of them. The fullest group ends the charge and the emptiest one ends the discharge. If the groups hold different amounts of charge, the pack only uses the part they share. Passive balancing puts a resistor and a switch across each group. A closed switch turns some of that group's charge into heat until it matches the others. It only takes charge out.

**The rule.** Every second the BMS reads the 13 voltages. A switch closes when its group is more than 10 mV above the lowest and opens again within 5 mV. All switches stay open while discharging or when anything reads over 45 C. A group reading 3.0 V or less is never bled. `packlab/balance.py:25`

The bleed is 0.1 A, about 40 ohm across a 4 V group, so 0.4 W of heat in each resistor that is on. It is a chosen round value, not from a datasheet.

### Limits of the balancing

- The bleed is a fixed 0.1 A. A real resistor draws less as the voltage falls.
- Heat from the resistors is not modeled. The temperature rule reads the cells only.
- Real boards may have to pause bleeding to get a clean reading, and some chips do not allow two neighbouring groups at once. Neither is modeled.
- The rule trusts its sensors. A sensor stuck high keeps bleeding its group past the floor. A sensor stuck low makes it bleed the other groups down towards the false reading.
- The state of charge gauge does not count the bleed current. `packlab/soc.py:18`
- The imbalance (4 points, 10 %) was chosen, not measured on real packs.
- The fault tests run with balancing off. Balancing might hide a slow leak from the cell spread check. That was not tested.

## The Kalman filter

Simulation only. No real cell, sensor or BMS. Numbers are in the [README](../README.md) and [soc-results.txt](soc-results.txt).

**In plain words.** There are two ways to know how full a battery is. One is to count the current going in and out. That is smooth, but it never notices it is wrong: a wrong start stays wrong and a sensor offset adds up (0.2 A for 4 hours is 0.8 Ah, which is 6.7 points of a 12 Ah pack). The other is to read the voltage. That knows roughly where the pack is, but it is noisy and the current moves it. The filter does both. Each second it counts, works out what the voltage should then be, and moves its estimate by a share of the difference. The share is bigger when it is unsure of its count and when the voltage curve is steep.

**The equations.**

```
state    soc, v_rc
predict  soc   = soc + I dt / (3600 Q)
         v_rc  = a v_rc + (1 - a) R1 I          a = exp(-dt / (R1 C1))
         P     = F P F' + noise                 F = diag(1, a)
measure  v_hat = OCV(soc) + v_rc + R0 I
         H     = [dOCV/dsoc, 1]
correct  K     = P H' / (H P H' + r)
         state = state + K (v - v_hat)
         P     = P - K H P
```

The code is `packlab/ekf.py:45`. P is a 2 by 2 table of how unsure the filter is. It is symmetric, so three numbers hold it. The filter is "extended" because the voltage curve is not a straight line: H uses the slope of the curve at the present estimate (`packlab/ekf.py:29`).

**Settings.** How fast it stops trusting its count: 1e-8 per second for charge and 1e-6 V^2 per second for the RC voltage. The variance it gives the voltage: 1e-2 V^2, which is (0.1 V) squared. That is far above the 5 mV sensor noise on purpose, because it also stands for everything wrong in the model. Its starting spread: 10 points and 10 mV.

The first and third numbers come from a grid search on tuning seeds (`scripts/soc_tune.py:45`). What mostly matters is their ratio. The tuning seeds (10000 to 10019) are not the reported ones (0 to 99), and a test checks they do not overlap. No setting, error size or case was changed after the reported seeds were first run.

**When it is worse than counting.** When the start is right and the voltage curve is flat or wrong. Counting never looks at the voltage, so the curve cannot hurt it. The filter believes the curve, and a steady voltage error becomes a steady charge error. In the middle of the normal curve one point of charge is about 6 mV. On the flat curve it is about 1 mV, so a 5 mV sensor offset is 5 points.

**Its own error bar.** It is not to be trusted. The maths assumes noise that averages out. A wrong curve, capacity or offset does not average out, but the filter still grows more sure with every sample.

**How it is tested.** `tests/test_ekf.py` has five checks. It also changes one line of the filter at a time and requires the checks to fail (`tests/test_ekf.py:75`). A slope half the true value still lets the filter fix a wrong start and track under load, because the slope changes how fast it moves, not where it settles. Only a one step calculation by hand and a comparison of the slope with the curve catch it.

### Limits of the filter comparison

- The simulated pack is the same kind of model as the filter's, with other numbers. No hysteresis, no effect of temperature on the curve or resistance, no second RC pair, no self discharge. A real lithium iron phosphate cell has strong hysteresis, so the flat case is probably kinder than real life.
- The error sizes and the four load profiles are chosen, not measured.
- It estimates the average of 13 groups from their average voltage. The weakest group is what really limits a pack.
- The current is constant within each 1 s step, so counting has no sampling error.
- Runs last 1.5 to 4 hours. Longer runs, where an offset adds up further, were not tried.
- "Worst" is the worst seen in 400 runs, not a guaranteed limit.
- The filter is not connected to the test runner or the mock gauge, and it was never run on a microcontroller.
- Not built: estimating capacity or a voltage offset as a third state, and giving the voltage less weight where the model is weak.
