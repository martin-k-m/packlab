# packlab

A small simulation of a lithium-ion series pack (13S4P by default), with protection, passive cell balancing and an automated test bench, in plain Python.

**This is a simulation.** No real cells, boards or instruments were used. The cell numbers are typical round values I did not measure. Passing tests here say nothing about a real battery.

Built with Claude Code.

![Highest and lowest cell voltage as one group starts to leak](docs/img/leaky-group.svg)

One simulated run, drawn by `python3 scripts/plot.py`.

## What is in it

| File | What it does |
|---|---|
| `packlab/cell.py`, `pack.py` | Cell model: voltage curve, resistance, one RC pair, simple heat. 13 groups of 4 in parallel |
| `packlab/protection.py` | Over-voltage, under-voltage, over-current, over-temperature, each an OK / PENDING / TRIPPED state machine |
| `packlab/balance.py` | Passive balancing: which groups to bleed |
| `packlab/soc.py` | State of charge: coulomb counting, corrected from voltage after a rest |
| `packlab/instruments.py` | Mock power supply, electronic load and scope that take SCPI-style commands |
| `packlab/smbus.py` | Mock fuel gauge: SMBus read word with a PEC (CRC-8) check |
| `packlab/runner.py` | Charge and discharge script, limit checks, anomaly flags, eight injected faults |

How it works, interview questions and weak points: [docs/EXPLAIN.md](docs/EXPLAIN.md).

## Results

From the CI run on 22 December 2026. All of it is about the simulation only.

| What | Result |
|---|---|
| Tests | 97 pass on Python 3.10 and 3.13 |
| `python3 -m packlab faults` | healthy run clean, all 8 injected faults caught |
| `python3 scripts/sweep.py` | each of the 8 faults caught in 50 of 50 random packs, nothing flagged before the fault; 0 of 200 healthy packs flagged |

The limits were chosen knowing the faults, and small faults are missed. See the weak points and the smallest-fault table in [docs/EXPLAIN.md](docs/EXPLAIN.md).

## Passive balancing

A resistor and a switch on each of the 13 groups bleed charge out of the high ones. The bleed is 0.1 A, a chosen round value, not from a datasheet. A switch closes when its group reads more than 10 mV above the lowest and opens again within 5 mV. All switches stay open while discharging or when anything reads over 45 C, and a group reading 3.0 V or less is never bled. The fault results above are with balancing off.

![Cell spread and usable capacity over ten cycles, with and without balancing](docs/img/balancing.svg)

Simulation only. Cycle 10 of 10, mean of 10 seeds, from `python3 scripts/balancing.py`. The last column is the highest any group reached in any seed.

| Pack | Balancing | Cell spread after charge | Usable capacity | Highest group |
|---|---|---|---|---|
| Matched | off | 5.8 mV | 11.47 Ah | 4.204 V |
| Uneven starting charge | off | 84.1 mV | 11.00 Ah | 4.250 V |
| Uneven starting charge | on | 4.0 mV | 11.48 Ah | 4.203 V |
| One weak group | off | 61.1 mV | 10.31 Ah | 4.251 V |
| One weak group | on | 43.6 mV | 10.70 Ah | 4.243 V |

Uneven means each group starts up to 4 points above or below half charge. Weak means one group holds 10 % less. The bleed is slow: the uneven packs take about five cycles to get level.

**Where it does not help.** Passive balancing cannot add charge to a weak group.

- The weak pack gets back 0.36 to 0.41 Ah. Without balancing the weak group fills first and trips over-voltage, which cuts the charge short (10 of 10 packs). With it, none trip in cycle 10.
- It is still 0.74 to 0.82 Ah short of the matched pack.
- The balancer never settles. In cycle 10 it still bleeds 1.28 Ah, summed over the groups, against 0.17 Ah for the uneven packs.
- The weak group still charges to 4.243 V, above the test runner's 4.23 V warning limit.

## Run it

Python 3.10 or newer, run from this folder. No packages needed except pytest for the tests.

```sh
python3 -m packlab faults                     # every fault must be caught, healthy must be clean
python3 scripts/sweep.py                      # 50 random packs per fault and 200 healthy ones, about 3 minutes
python3 scripts/balancing.py                  # balancing on and off over ten cycles, a few minutes
python3 scripts/plot_balancing.py             # redraw docs/img/balancing.svg, a few minutes
python3 -m packlab run                        # one healthy charge and discharge
python3 -m packlab run --fault leaky_group    # one fault
python3 -m packlab run --csv log.csv          # also write a log row every 10 s
python3 -m packlab console                    # type SCPI commands by hand

python3 -m pip install pytest
python3 -m pytest
```
