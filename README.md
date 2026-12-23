# packlab

A small simulation of a lithium-ion series pack (13S4P by default) and an automated test bench for it, in plain Python.

**This is a simulation.** No real cells, boards or instruments were used. The cell numbers are typical round values I did not measure. Passing tests here say nothing about a real battery.

Built with Claude Code.

![Highest and lowest cell voltage as one group starts to leak](docs/img/leaky-group.svg)

One simulated run, drawn by `python3 scripts/plot.py`.

## What is in it

| File | What it does |
|---|---|
| `packlab/cell.py`, `pack.py` | Cell model: voltage curve, resistance, one RC pair, simple heat. 13 groups of 4 in parallel |
| `packlab/protection.py` | Over-voltage, under-voltage, over-current, over-temperature, each an OK / PENDING / TRIPPED state machine |
| `packlab/soc.py` | State of charge: coulomb counting, corrected from voltage after a rest |
| `packlab/instruments.py` | Mock power supply, electronic load and scope that take SCPI-style commands |
| `packlab/smbus.py` | Mock fuel gauge: SMBus read word with a PEC (CRC-8) check |
| `packlab/runner.py` | Charge and discharge script, limit checks, anomaly flags, eight injected faults |

How it works, interview questions and weak points: [docs/EXPLAIN.md](docs/EXPLAIN.md).

## Results

From the CI run on 22 December 2026. All of it is about the simulation only.

| What | Result |
|---|---|
| Tests | 83 pass on Python 3.10 and 3.13 |
| `python3 -m packlab faults` | healthy run clean, all 8 injected faults caught |
| `python3 scripts/sweep.py` | each of the 8 faults caught in 50 of 50 random packs, nothing flagged before the fault; 0 of 200 healthy packs flagged |

The limits were chosen knowing the faults, and small faults are missed. See the weak points and the smallest-fault table in [docs/EXPLAIN.md](docs/EXPLAIN.md).

## Run it

Python 3.10 or newer, run from this folder. No packages needed except pytest for the tests.

```sh
python3 -m packlab faults                     # every fault must be caught, healthy must be clean
python3 scripts/sweep.py                      # 50 random packs per fault and 200 healthy ones, about 3 minutes
python3 -m packlab run                        # one healthy charge and discharge
python3 -m packlab run --fault leaky_group    # one fault
python3 -m packlab run --csv log.csv          # also write a log row every 10 s
python3 -m packlab console                    # type SCPI commands by hand

python3 -m pip install pytest
python3 -m pytest
```
