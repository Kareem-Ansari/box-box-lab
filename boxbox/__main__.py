"""Command line entry point: python -m boxbox <command>"""

import argparse

import pandas as pd

from boxbox import (
    championship,
    circuits,
    clean,
    laps,
    live,
    pit_backtest,
    quali,
    quali_backtest,
    race,
    recommend,
    recommend_backtest,
    results,
    sources,
    stops,
    strategy,
    tyre,
    tyre_backtest,
    web,
    web_championship,
    web_predictions,
)


def safety_cars(args):
    periods = circuits.neutralisations(
        circuits.prepare_laps(clean.add_context(pd.read_parquet("data/laps.parquet")))
    )
    if args.race is None:
        table = circuits.safety_car_summary(periods)
        print("Dry races since 2018 in which one came out, per circuit")
    else:
        season = int(periods["season"].max()) + 1
        track = tyre.circuit(season, args.race)
        columns = ["season", "laps", "sc_starts", "vsc_starts", "sc_lap1"]
        table = periods[periods["circuit"] == track][columns].sort_values("season")
        if table.empty:
            known = ", ".join(sorted(periods["circuit"].unique()))
            raise ValueError(f"unknown race {args.race!r}. Known: {known}")
        print(f"{track}: safety cars in each dry race")
    print(table.to_string(index=False))


def load_car(args):
    """Past laps, the circuit and the car a pit command asks about."""
    history = circuits.History(clean.add_context(pd.read_parquet("data/laps.parquet")))
    year = args.year or int(history.stints["season"].max()) + 1
    track = tyre.circuit(year, args.race)
    known = sorted(history.periods["circuit"].unique())
    if track not in known:
        if args.laps is None:
            raise ValueError(f"unknown race {args.race!r}. Known: {', '.join(known)}")
        print(f"No history for {args.race!r}: using all-circuit averages.")
    state = strategy.State(
        args.compound, args.lap, args.age, tuple(args.used), args.stops, args.track
    )
    return history, year, track, state


def pit_window(args):
    history, year, track, state = load_car(args)
    before = state.lap == 1 and state.age == 1 and not state.used
    if state.compound is None and not before:
        raise ValueError("during a race, give the tyre the car is on with --compound")
    strategy.describe(history, year, track, args.laps, state)


def likely_stop(args):
    history, year, track, state = load_car(args)
    stops.describe(history, year, track, args.laps, state, args.gap_ahead, args.gap_behind)


def recommend_plans(args):
    past = recommend.load_past()
    year = args.year or int(past.weekends["season"].max())
    track = tyre.circuit(year, args.race)
    recommend.describe(past, year, args.race, track, args.laps, args.driver)


def quali_predict(args):
    rows = quali.load()
    year = args.year or int(rows["season"].max())
    quali.describe(rows, year, args.race)


def web_export(args):
    web.export()
    print("Predicting past weekends for the web page (a few minutes).")
    content = web_predictions.build()
    web.write_json(content, web.OUT.with_name("predictions.json"))
    print(f"Wrote {len(content['weekends'])} weekends to {web.OUT.with_name('predictions.json')}.")
    print("Simulating the championship after every round (a minute or two).")
    web.write_json(web_championship.build(), web.OUT.with_name("championship.json"))
    sources.write_status()


def replay(args):
    inputs = web_predictions.replay_inputs(args.season, args.race, args.stage)
    content = web_predictions.build(inputs)
    web.write_json(content, web.OUT.with_name("predictions.json"))
    print(f"The page now shows the site as it was after {args.stage} of {args.season} {args.race}.")


def add_car_options(command, need_compound):
    command.add_argument("--race", required=True, help='for example "Bahrain Grand Prix"')
    command.add_argument("--year", type=int, help="default: the season after the data")
    command.add_argument("--laps", type=int, help="race distance; default: as last time")
    command.add_argument("--lap", type=int, default=1, help="lap the car is on now")
    command.add_argument(
        "--compound", type=str.upper, choices=circuits.COMPOUNDS, required=need_compound
    )
    command.add_argument("--age", type=int, default=1, help="laps on these tyres, this one too")
    command.add_argument(
        "--used",
        type=str.upper,
        choices=circuits.COMPOUNDS,
        nargs="*",
        default=[],
        help="compounds raced earlier today",
    )
    command.add_argument("--stops", type=int, default=0, help="stops already made")
    command.add_argument("--track", choices=list(strategy.TRACK), default="green")


def build_parser():
    parser = argparse.ArgumentParser(prog="python -m boxbox", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text, run):
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.set_defaults(run=run)
        return command

    add("download-laps", "download lap data, 2018 to 2026", lambda args: laps.download())
    add("download-practice", "download practice laps", lambda args: laps.download_practice())
    command = add(
        "download-results",
        "download race results",
        lambda args: results.download_latest() if args.latest else results.download(),
    )
    command.add_argument("--latest", action="store_true", help="newest release, not the pinned one")
    add(
        "download-qualifying",
        "download the qualifying of a weekend in progress",
        lambda args: live.download(),
    )
    command = add(
        "sources",
        "check for new data since the site was built",
        lambda args: sources.check(args.published),
    )
    command.add_argument("--published", help="address of the live site's status.json")
    command = add("replay", "show a past weekend on the web page as if it were live", replay)
    command.add_argument("--season", type=int, required=True)
    command.add_argument("--race", required=True, help='for example "Singapore Grand Prix"')
    command.add_argument("--stage", choices=["practice", "qualifying"], required=True)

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

    add("pit-backtest", "score the pit window models", lambda args: pit_backtest.backtest())
    add_car_options(add("pit-window", "best lap to pit", pit_window), need_compound=False)
    command = add("likely-stop", "when the team will probably pit", likely_stop)
    add_car_options(command, need_compound=True)
    command.add_argument("--gap-ahead", type=float, default=stops.USUAL_GAP, help="seconds")
    command.add_argument("--gap-behind", type=float, default=stops.USUAL_GAP, help="seconds")

    command = add("safety-cars", "safety car and VSC history of each circuit", safety_cars)
    command.add_argument("--race", help="one circuit, race by race")

    command = add("recommend", "suggest each driver's strategy after qualifying", recommend_plans)
    command.add_argument("--race", required=True, help='for example "Bahrain Grand Prix"')
    command.add_argument("--year", type=int, help="default: the latest season with results")
    command.add_argument("--laps", type=int, help="race distance; default: as last time")
    command.add_argument("--driver", type=str.upper, help="show more plans for one driver")

    command = add(
        "recommend-backtest",
        "check the simulator against past races",
        lambda args: recommend_backtest.backtest(args.advice),
    )
    command.add_argument("--advice", action="store_true", help="also compare advice with teams")

    command = add("quali", "predict qualifying from practice", quali_predict)
    command.add_argument("--race", required=True, help='for example "Monaco Grand Prix"')
    command.add_argument("--year", type=int, help="default: the latest season with results")
    add("quali-backtest", "score the qualifying model", lambda args: quali_backtest.backtest())
    add("web-export", "write the data the web pages read", web_export)

    add(
        "championship-backtest",
        "score the championship simulator after every past round",
        lambda args: championship.backtest(),
    )
    command = add(
        "championship",
        "title odds as they stood after a round",
        lambda args: championship.describe(args.year, args.round),
    )
    command.add_argument("--year", type=int, required=True)
    command.add_argument("--round", type=int, required=True)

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
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (ValueError, FileNotFoundError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
