# packlab, explained

**Built with Claude Code.** Claude wrote the code, tests and this page. Before you present it as your work, read the code and be able to explain it, and say how it was built if asked.

**It is a simulation.** No real cells, BMS boards or bench instruments were used. The cell numbers are typical round values that nobody measured. It is not a model or design of any real pack. 13S4P is just the default size.

## How it works in plain words

**The pack.** 13S4P means 13 groups in series, each group 4 cells in parallel. A group acts like one big cell: 4 times the capacity, a quarter of the resistance (`packlab/cell.py:46`). Every group carries the same current. Each group gets a slightly different capacity and resistance, because real cells differ (`packlab/pack.py:14`).

**One cell.** Its voltage is three things added up: the resting voltage, which depends on how full it is (a lookup table, `packlab/cell.py:12`); an instant step of current times resistance; and a slow part that builds and fades over about 30 seconds (`packlab/cell.py:77`). It also warms up from losses and cools toward room temperature.

**Protection.** Four watchers: over-voltage, under-voltage, over-current, over-temperature. Each is OK, PENDING or TRIPPED (`packlab/protection.py:45`). Over-voltage blocks charging only. Under-voltage blocks discharging only. The other two block both.

**State of charge.** Add up current over time (coulomb counting). Errors pile up, so after 3 minutes of rest, look the voltage up in the table and nudge the estimate toward it (`packlab/soc.py:14`).

**Instruments.** A mock power supply, electronic load and scope that take text commands like `VOLT 54.6` or `MEAS:CURR?` (`packlab/instruments.py:11`). The supply charges at constant current, then holds constant voltage.

**Gauge.** A mock fuel gauge answers SMBus "read word" with a check byte (`packlab/smbus.py:43`).

**Test runner.** Charges at 6 A, rests, discharges at 12 A, rests (`packlab/runner.py:21`). Every simulated second it checks limits and compares the BMS's readings with the instruments (`packlab/runner.py:105`). If protection trips, it stops the test. Eight faults can be injected 300 s in (`packlab/runner.py:58`).

## Numbers from real runs

Run on a Windows laptop under WSL2 Ubuntu. All are about the simulation only.

- 97 tests passed on Python 3.13.18 and on Python 3.10.22.

- All 8 injected faults were caught in 50 of 50 random packs each, with nothing flagged before the fault started.
- 200 healthy random packs: 0 flagged.
- Closest healthy runs came to the limits: cell spread 0.047 V (limit 0.10), temperature spread 1.7 C (limit 8), sum mismatch 0.034 V (limit 0.15), current mismatch 0.099 A (limit 0.5), highest cell 4.213 V (limit 4.23).
- Smallest faults, 5 packs each:

| Fault | Missed | Caught |
|---|---|---|
| Extra heat in one group | 1 W, 2 W | 4 W and up |
| Resistance of one group | 1.5 times | 2 times and up |
| Internal leak | none of those tried | 0.1 A and up |
| Current sensor offset | 0.2 A | 0.4 A in 4 of 5, 0.6 A in 5 of 5 |

The 50-pack and 200 healthy pack runs are `scripts/sweep.py`, which takes about 3 minutes and runs in CI. The smallest-fault table came from a one-off script that is not in the repo.

## Eight likely interview questions

**1. How do you estimate state of charge, and why two methods?**
Coulomb counting is smooth and fast but drifts with sensor error and needs a right starting point. Voltage gives an absolute answer but only when the cell is rested. I count all the time and correct at rest. `packlab/soc.py:14`

**2. Why not read state of charge from voltage while discharging?**
Under load the voltage also includes current times resistance and a slow RC part, so the cell looks emptier than it is. The middle of the curve is also flat, so a small voltage error is a big charge error. `packlab/soc.py:18`, `packlab/cell.py:74`

**3. What are the trip delay and hysteresis for?**
The delay stops one noisy sample from opening the switches. Hysteresis (trip at 4.25 V, clear below 4.15 V) stops it switching on and off around one value. `packlab/protection.py:24`, `packlab/protection.py:45`

**4. Why four small state machines and not one?**
Two faults can happen at once. In a badly unbalanced pack one group can be over-voltage while another is under-voltage. A single state would leave one switch closed. `packlab/protection.py:95`, `tests/test_protection.py:70`

**5. How would you know a sensor is lying?**
Measure the same thing two ways. The 13 cell readings should add up to the pack voltage on the scope, and the BMS current should match the shunt. `packlab/runner.py:122`

**6. What is the PEC byte in SMBus?**
A CRC-8 over every byte of the transfer, including both address bytes and the command. The host works it out again and rejects the data if it differs. It detects errors, it does not fix them. `packlab/smbus.py:28`, `packlab/smbus.py:70`

**7. How do you automate bench equipment safely?**
Turn outputs off before changing setup, send the settings, then read the error queue, because a refused setting is otherwise silent. Stop on a protection trip and leave outputs off. `packlab/runner.py:144`, `packlab/runner.py:205`

**8. How do you know your tests are any good?**
Break things on purpose and check each is caught, and check healthy packs are not flagged. Then shrink the faults to find what is missed (table above). `tests/test_runner.py:7`, `tests/test_runner.py:15`

## Weak points

Say these yourself before someone else finds them.

1. **The gauge knows the exact curve the model uses.** The healthy-run error (0.05 points at most) is far better than a real gauge. It only shows the code is consistent.
2. **A current sensor offset defeats the voltage correction.** With a 1.5 A offset the gauge never sees "no current", so it never decides the pack is resting. It ended 14.5 points wrong. A real gauge zeroes the sensor while the switches are open.
3. **A wrong starting guess lasts until the first rest.** Started at 80% when the truth was 50%, it read 100% at 30 minutes when the truth was 75%.
4. **The limits were chosen knowing the faults,** and the injected faults are large. Small ones are missed (table above).
5. **A stuck sensor can hide a real over-voltage.** Protection trusts its own sensors. Only the test runner notices.
6. **One second time step.** Real short circuit protection is hardware that acts in microseconds. Nothing here models it.
7. **Missing things a real BMS has:** no charging below 0 C, a lower temperature limit for charging than discharging, gentle precharge of an empty pack.
8. **The buses and instruments are shallow.** No I2C clock or ACK, no VISA, no timeouts, short SCPI forms only. The gauge is filled from the same BMS values and only its check byte is tested.

## Ten minute try-it list

Run from the repo folder with Python 3.10 or newer. Nothing to install.

1. (1 min) `python3 -m packlab faults`. Eight faults caught, healthy clean.
2. (1 min) `python3 -m packlab run --fault high_resistance`. A cell spread flag, then over-voltage trips. Why would high resistance raise voltage while charging?
3. (1 min) `python3 -m packlab run --fault current_sensor_offset`. Look at the state of charge error and explain it (weak point 2).
4. (3 min) `python3 -m packlab console`, then type:
   ```
   psu VOLT 54.6
   psu CURR 6
   psu OUTP ON
   step 600
   scope MEAS:VAV? CHAN1
   psu OUTP OFF
   load CURR 35
   load INP ON
   step 2
   step 40
   quit
   ```
   35 A is over the 30 A limit, so it trips. It clears after 30 quiet seconds and trips again, because the load is still on.
5. (1 min) See the gauge bytes (low byte, high byte, check byte) for 48.1 V:
   `python3 -c "from packlab import smbus; g = smbus.MockGauge(); g.update(48.1, -12, 25, 0.5, []); print(g.transfer(smbus.VOLTAGE).hex())"`
6. (3 min) In `packlab/protection.py` change `cell_max_v` from 4.25 to 4.18. Guess what `python3 -m packlab run` will do, run it, then undo the change.

## If asked about balancing

Simulation only. No real resistor, switch or cell.

**In plain words.** The 13 groups are in series, so the same current goes through all of them. The fullest group ends the charge and the emptiest one ends the discharge. If the groups hold different amounts of charge, the pack only uses the part they share. Passive balancing puts a resistor and a switch across each group. A closed switch turns some of that group's charge into heat until it matches the others. It only takes charge out.

**The rule.** Every second the BMS reads the 13 voltages. A switch closes when its group is more than 10 mV above the lowest and opens again within 5 mV. All switches stay open while discharging or when anything reads over 45 C. A group reading 3.0 V or less is never bled. `packlab/balance.py:25`

The bleed is 0.1 A, about 40 ohm across a 4 V group, so 0.4 W of heat in each resistor that is on. It is a chosen round value, not from a datasheet.

### Six likely questions

**1. Why passive and not active balancing?**
Passive is a resistor and a switch per group, so it is cheap and easy to check. It wastes charge as heat and can only bring high groups down. Active balancing moves charge from one group to another with converters, so it can help a weak group, but it has more parts and more ways to fail. Only passive is built here. `packlab/balance.py:1`

**2. Why a threshold and hysteresis?**
The readings are noisy (2 mV in this model, `packlab/bench.py:31`). Without a threshold the balancer would chase noise. Without the gap between 10 mV and 5 mV a switch near the line would flick on and off. `packlab/balance.py:34`

**3. Why not balance during discharge?**
Under load a reading includes current times resistance, and resistance differs between groups, so a high reading may not mean more charge. Bleeding would also waste charge while the load is asking for it. `packlab/balance.py:31`

**4. How do you know it cannot drain a group flat?**
The floor is 3.0 V, above the 2.8 V under-voltage trip (`packlab/protection.py:27`). A test rests a pack for 12 simulated hours with one group far below the rest (`tests/test_balance.py:89`). A planted copy of the rule with no floor fails the same check (`tests/test_balance.py:101`). The catch: the floor uses the same sensors, so a sensor stuck high gets past it (`tests/test_balance.py:106`).

**5. Does it fix a weak group?**
No. It cannot add charge. In the runs it got back 0.36 to 0.41 Ah, because without it the weak group fills first, trips over-voltage and ends the charge early. The pack stayed 0.74 to 0.82 Ah short of a matched one. `scripts/balancing.py:38`, `scripts/balancing.py:110`

**6. Why does it keep bleeding when one group is weak?**
The rule compares voltages, and the weak group fills and empties fastest. It reads lowest near empty and highest near full. So each cycle the balancer bleeds the other twelve while the weak one is low, then the weak one when it is high. The two roughly cancel, so most of that charge is just heat: 1.28 Ah in cycle 10, summed over the groups. `packlab/balance.py:30`

### Limits of the balancing

- The bleed is a fixed 0.1 A. A real resistor draws less as the voltage falls.
- Heat from the resistors is not modeled. The temperature rule reads the cells only.
- Real boards may have to pause bleeding to get a clean reading, and some chips do not allow two neighbouring groups at once. Neither is modeled.
- The rule trusts its sensors. A sensor stuck high keeps bleeding its group past the floor. A sensor stuck low makes it bleed the other groups down towards the false reading.
- The state of charge gauge does not count the bleed current. `packlab/soc.py:16`
- The imbalance (4 points, 10 %) was chosen, not measured on real packs.
- The fault tests run with balancing off. Balancing might hide a slow leak from the cell spread check. That was not tested.

### Five minute try-it

1. (1 min) `python3 -m pytest -q tests/test_balance.py`. This one needs pytest.
2. (2 min) In `packlab/balance.py` set `floor_v` to 2.00. Guess which tests will fail, run step 1 again, then undo. Two fail.
3. (2 min) One uneven pack over five cycles, balancing off and then on:
   ```sh
   cd scripts
   python3 -c "
   import balancing as b
   for on in (False, True):
       for n, c in enumerate(b.run('uneven charge', 0, on, cycles=5), 1):
           print(on, n, round(c['spread_v'] * 1000, 1), 'mV', round(c['capacity_ah'], 2), 'Ah')
   "
   ```
   Off: the spread stays at 78.2 mV and the capacity at 11.07 Ah. On: the spread falls from 65.1 mV to 3.4 mV and the capacity rises from 11.16 to 11.48 Ah.
