# packlab

A model of a lithium-ion series pack (13S4P by default) with protection, passive cell balancing, two state of charge estimators and an automated test bench, in plain Python.

**No real cells, boards or instruments were used.** The cell numbers are typical round values that were not measured. Passing tests here say nothing about a real battery.

## Try it

Python 3.10 or newer. Nothing to install.

```sh
git clone https://github.com/martin-k-m/packlab && cd packlab
python3 -m packlab faults                     # a healthy pack, then eight faults
python3 -m packlab run --fault leaky_group    # one test, ending in FAIL because the fault is caught
python3 -m packlab console                    # type commands at the mock instruments
```

In `console`, `load CURR 12`, `load INP ON`, `step 60` discharges the pack for a minute.

## What is made up

| Part | What it really is |
|---|---|
| Cells and pack | Equations with chosen round numbers and a made-up voltage curve |
| Sensors | The true model values plus chosen noise |
| Protection | Python that stops the model's current. No transistors, no timing below 1 s |
| Instruments | Python objects that answer a few text commands |
| Fuel gauge | Bytes and a check byte. No bus |
| Faults | Changes this repo makes to its own model |

## Limits

- The fault limits were chosen knowing the faults, and small faults are missed.
- A supply that dies late in the constant voltage phase still passes. In one healthy run that phase starts near 3270 s and charging ends near 4090 s. Deaths tried at 3420 s or later passed, for example at 3500 s: the current drops to zero, the runner takes that as a finished charge, and nothing is flagged.
- Protection switches back on by itself, so a load left on is connected again and again.
- From a right start on a flat voltage curve, the Kalman filter does worse than counting.
- More weak points: [docs/EXPLAIN.md](docs/EXPLAIN.md).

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
| `packlab/ekf.py` | State of charge: a two state extended Kalman filter |
| `packlab/instruments.py` | Mock power supply, electronic load and scope that take SCPI-style commands |
| `packlab/smbus.py` | Mock fuel gauge: SMBus read word with a PEC (CRC-8) check |
| `packlab/runner.py` | Charge and discharge script, limit checks, anomaly flags, eight injected faults |

How it works and its weak points: [docs/EXPLAIN.md](docs/EXPLAIN.md).

## Results

From runs on 26 December 2026 on a laptop (WSL2 Ubuntu). CI reruns them on each pull request. All of it is about the simulation only.

| What | Result |
|---|---|
| Tests | 125 pass on Python 3.10 and 3.13 |
| `python3 scripts/soc_study.py` | Kalman filter 1.3 points RMS error, coulomb counting 11.0, from a wrong start. From a right start on a flat voltage curve, the filter is worse: 6.7 against 2.1 |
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

## State of charge: a Kalman filter against coulomb counting

![State of charge error over time for coulomb counting and the Kalman filter, in three simulated runs](docs/img/soc-error.svg)

Simulation only. `packlab/ekf.py` is an extended Kalman filter with two states, the charge and the voltage on the RC pair. The whole update is one short function. It is compared with plain coulomb counting, against the simulator's true state of charge.

**What is wrong on purpose.** Both methods read the same noisy sensors and believe the same nominal cell. The simulated pack differs from that belief. These sizes are chosen round values, not measured.

| Error | Size in each run |
|---|---|
| Current sensor | offset up to 0.2 A either way, noise 0.05 A |
| Voltage sensor | offset up to 5 mV either way, noise 5 mV per cell |
| Starting guess | wrong by up to 20 points (and scored again with the right one) |
| True cell | capacity 90 to 105 % of nominal, resistances 70 to 150 % |
| True voltage curve | moved up to 10 mV, bent by about 5 mV per table point |

**Four cases.** "Expected" is the table above. "Flat curve" uses a made-up curve shaped like lithium iron phosphate. "Wrong curve" puts the true curve another 40 mV away. "Old pack" has 70 to 80 % of the capacity and 2 to 3 times the resistance.

**Kept apart.** The filter's two settings were picked on seeds 10000 to 10019 (`python3 scripts/soc_tune.py`). The table uses seeds 0 to 99, which played no part. There are four load profiles, so each row is 400 runs.

RMS and worst error in points of state of charge. Worst is over every second of every run, the first one included.

| Case | Start | Counting RMS | Counting worst | Filter RMS | Filter worst | Runs where the filter was worse |
|---|---|---|---|---|---|---|
| Expected | wrong | 11.0 | 24.7 | **1.3** | 13.6 | 13 of 400 |
| Expected | right | 2.1 | 9.5 | **1.3** | 6.8 | 123 of 400 |
| Flat curve | wrong | 11.0 | 24.7 | **6.5** | 26.1 | 115 of 400 |
| Flat curve | right | **2.1** | 9.5 | 6.7 | 24.7 | 354 of 400 |
| Wrong curve | wrong | 11.0 | 24.7 | **5.4** | 15.6 | 109 of 400 |
| Wrong curve | right | **2.1** | 9.5 | 5.4 | 11.4 | 394 of 400 |
| Old pack | wrong | 13.7 | 38.5 | **4.1** | 24.8 | 34 of 400 |
| Old pack | right | 8.2 | 25.9 | **4.1** | 23.7 | 88 of 400 |

**What it shows.**

- In the expected case most of the filter's win is forgetting a wrong start. With a right start it is 1.3 against 2.1, and counting is still better in 123 of 400 runs.
- **Where it does worse:** on a flat curve or a wrong curve, from a right start, its error is 2.6 to 3.2 times that of counting. On a flat curve its worst case is worse than counting's from either start.
- **Do not trust its own error bar.** A filter whose assumptions hold would have the truth within 2 sigma about 95 % of the time. Here it was 45 % in the expected case and 1 % with the wrong curve. The filter assumes random noise. A wrong curve is a steady offset.
- Settings of its own did not rescue the flat curve. On the tuning runs they moved the RMS error from 6.54 to 5.75 points.
- The repo's earlier gauge (counting plus a correction after a rest) stayed close to plain counting: 10.6 against 11.0 in the expected case. Only the cycle profile rests long enough for it, and there it changed anything in 51 of 100 runs under these sensor errors. It was not retuned. On a flat curve from a right start it was worse than counting: 2.6 against 2.1, worst 16.6 against 9.5.

Every profile on its own, and the worst error after the first 10 minutes, are in [docs/soc-results.txt](docs/soc-results.txt). CI reruns the study and fails if that file no longer matches.

**The tests catch planted bugs.** Each row is one line of `packlab/ekf.py` changed on purpose (`tests/test_ekf.py`).

| Planted bug | Wrong start fixed at rest | Right start stays right under load | Counts charge | One correction worked by hand | Slope against the curve |
|---|---|---|---|---|---|
| Correction has the wrong sign | caught | | | caught | |
| Charge counted with the wrong sign | | caught | caught | | |
| I*R has the wrong sign | | caught | | | |
| Voltage slope is half the truth | | | | caught | caught |
| Voltage slope from the next table segment | | | | | caught |

The two behaviour checks miss a wrong slope. The slope changes how fast the filter moves, not where it settles, so it needs a check of its own.

## Run it

Python 3.10 or newer, run from this folder. No packages needed except pytest for the tests.

```sh
python3 -m packlab faults                     # every fault must be caught, healthy must be clean
python3 scripts/sweep.py                      # 50 random packs per fault and 200 healthy ones, about 3 minutes
python3 scripts/balancing.py                  # balancing on and off over ten cycles, a few minutes
python3 scripts/plot_balancing.py             # redraw docs/img/balancing.svg, a few minutes
python3 scripts/soc_study.py                  # Kalman filter against coulomb counting, a few minutes
python3 scripts/soc_tune.py                   # how the filter's two settings were picked, a few minutes
python3 scripts/plot_soc.py                   # redraw docs/img/soc-error.svg, a minute or two
python3 -m packlab run                        # one healthy charge and discharge
python3 -m packlab run --fault leaky_group    # one fault
python3 -m packlab run --csv log.csv          # also write a log row every 10 s
python3 -m packlab console                    # type SCPI commands by hand
```

The Mac's zsh reads a `#` comment at the end of a pasted line as part of the command. Run `setopt interactivecomments` once first, or leave the comments off.

For the tests, pytest goes in a folder of its own. A plain `pip install` is refused on Homebrew and recent Ubuntu. If the first line fails on Ubuntu, run `sudo apt install python3-venv`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest
```
