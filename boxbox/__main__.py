"""Command line entry point: python -m boxbox <command>"""

import argparse

from boxbox import clean, laps, race, results, tyre, tyre_backtest


def build_parser():
    parser = argparse.ArgumentParser(prog="python -m boxbox", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text, run):
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.set_defaults(run=run)
        return command

    add("download-laps", "download lap data, 2018 to 2026", lambda args: laps.download())
    add("download-practice", "download practice laps", lambda args: laps.download_practice())
    add("download-results", "download race results", lambda args: results.download())

    command = add("clean", "remove misleading laps", lambda args: clean.clean_file(args.gap))
    command.add_argument("--gap", type=float, default=1.5, help="traffic rule in seconds")

    add("tyre", "fit the tyre model", lambda args: tyre.fit())

    command = add(
        "tyre-backtest",
        "score the tyre model on unseen races",
        lambda args: tyre_backtest.backtest(args.traffic, args.practice),
    )
    command.add_argument("--traffic", action="store_true", help="also compare traffic rules")

    command.add_argument(
        "--practice", action="store_true", help="also score a blend with practice long runs"
    )

    add("race-backtest", "score the race odds model", lambda args: race.backtest())

    command = add(
        "race-predict",
        "odds for one race",
        lambda args: race.predict(args.year, args.round),
    )
    command.add_argument("--year", type=int, required=True)
    command.add_argument("--round", type=int, required=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
