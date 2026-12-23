"""Command line: python -m packlab run | faults | console"""
import argparse
import csv
import sys

from .bench import Bench
from .pack import Pack
from .runner import FAULTS, run

CONSOLE_HELP = """commands:
  psu|load|scope <SCPI command>   for example: psu VOLT 54.6   or   psu *IDN?
  step <seconds>                  let time pass, then show the pack
  quit"""


def show(report):
    print(f"simulated time {report.seconds / 3600:.2f} h, "
          f"{report.ah_in:.2f} Ah in, {report.ah_out:.2f} Ah out")
    print(f"state of charge error: max {report.soc_error_max * 100:.2f} points, "
          f"end {report.soc_error_end * 100:.2f} points")
    for kind, (time_s, detail) in report.anomalies.items():
        print(f"  ANOMALY {kind} at {time_s:.0f} s ({detail})")
    if report.aborted:
        print("test aborted by protection")
    print("PASS" if report.passed else "FAIL")


def fault_table(seed):
    """Every injected fault must raise its anomaly; a healthy pack must raise none."""
    healthy = run(seed=seed)
    ok = healthy.passed
    print(f"{'healthy':24}{'no anomalies' if ok else 'FALSE ALARM ' + str(healthy.anomalies)}")
    for name, fault in FAULTS.items():
        report = run(fault=name, seed=seed)
        if fault.expect in report.anomalies:
            time_s = report.anomalies[fault.expect][0]
            result = f"caught by {fault.expect} at {time_s:.0f} s"
            if report.aborted:
                result += ", protection tripped"
        else:
            result, ok = f"MISSED (wanted {fault.expect})", False
        print(f"{name:24}{result}")
    return ok


def console():
    bench = Bench(Pack())
    instruments = {"psu": bench.psu, "load": bench.load, "scope": bench.scope}
    print(CONSOLE_HELP)
    while True:
        try:
            name, _, rest = input("> ").strip().partition(" ")
        except EOFError:
            return
        try:
            if name == "quit":
                return
            elif name == "step":
                for _ in range(int(rest)):
                    m, trips = bench.tick()
                    for trip in trips:
                        print(f"  trip: {trip} at {bench.time_s:.0f} s")
                m = bench.sense()
                print(f"  t={bench.time_s:.0f} s  pack {sum(m.cell_v):.2f} V  "
                      f"{m.current_a:+.2f} A  cells {min(m.cell_v):.3f}..{max(m.cell_v):.3f} V  "
                      f"max {max(m.temps_c):.1f} C  tripped {bench.bms.tripped()}")
            elif name in instruments and "?" in rest:
                print(" ", instruments[name].query(rest))
            elif name in instruments and rest:
                instruments[name].write(rest)
            else:
                print(CONSOLE_HELP)
        except ValueError as error:
            print(" ", error)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="packlab", description="Simulated battery pack bench")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("run", help="run one charge and discharge test")
    one.add_argument("--fault", choices=sorted(FAULTS))
    one.add_argument("--seed", type=int, default=0)
    one.add_argument("--series", type=int, default=13)
    one.add_argument("--parallel", type=int, default=4)
    one.add_argument("--soc", type=float, default=0.5, help="true starting charge, 0..1")
    one.add_argument("--soc-guess", type=float, help="what the gauge believes at the start")
    one.add_argument("--csv", help="write a log row every 10 s to this file")
    table = sub.add_parser("faults", help="inject every fault and check it is caught")
    table.add_argument("--seed", type=int, default=0)
    sub.add_parser("console", help="type SCPI commands at the mock instruments")
    args = parser.parse_args(argv)

    if args.command == "faults":
        return 0 if fault_table(args.seed) else 1
    if args.command == "console":
        console()
        return 0
    report = run(fault=args.fault, seed=args.seed, series=args.series,
                 parallel=args.parallel, soc=args.soc, soc_guess=args.soc_guess)
    show(report)
    if args.csv and report.rows:
        with open(args.csv, "w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=report.rows[0])
            writer.writeheader()
            writer.writerows(report.rows)
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
