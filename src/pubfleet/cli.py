"""pubfleet: what a control plane runs across many repositories.

    pubfleet board --out DIR --repos FILE [--rules FILE] [--replay FILE] [--record FILE]
    pubfleet board-publish --url URL --tenant TENANT [--file FILE]
    pubfleet state --check | --repos-for board|govern|deploy | --discover [--body PATH] [FILE]
    pubfleet variables --check|--apply [--state FILE] [--repos FILE | REPO...]
    pubfleet runners --check|--apply [--state FILE] [--month YYYY-MM]
    pubfleet freshness [--json] (DIR... | --repos FILE [DIR])
    pubfleet cycles --repos FILE [--replay FILE] [--record FILE]
    pubfleet pubrules-api --check
    pubfleet floors --check [--base FILE] | --propose ADVISORIES [--today DATE] | --expired [--write] --repos DIR... | --advisories OUT [--ready] --repos DIR... [FILE]
    pubfleet heal floors FLOORS [--rules FILE] [--no-trial] [--out FILE]
    pubfleet in-step
    pubfleet healing --check | --issues TOLD --repo OWNER/NAME --governed JSON [--passes P] [FILE]
    pubfleet nightly-causes --repo OWNER/NAME [--commit SHA] [--where pr|main] [--pr N] [--result FILE] [--stopped]
    pubfleet fleet-runs --check [--owner OWNER] [--workflows DIR] | --set NAME [--at T,..] [--days D,..] [--late-after M] [FILE]
    pubfleet third-party --locks BASE HEAD --out FILE | --read FILE --out DIR [--minutes M]
        | --told ZIP --repo OWNER/NAME --pr N --run ID
    pubfleet sla --derive|--budget [--state FILE] [--replicas SERVICE/SENDER=N ...] [--offline]

Each reads GitHub through `gh`, with a token the command's help names, and
judges by the pubrules installed beside it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pubrules.api import confined

from . import __version__


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pubfleet", description=__doc__.split("\n")[0])
    parser.add_argument("--version", action="version", version=f"pubfleet {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("board", help="grade every listed repository A to E into "
                                          "board.json and a static index.html")
    p.add_argument("--out", type=Path, required=True, help="the directory to write them to")
    p.add_argument("--repos", type=Path, metavar="FILE", required=True,
                   help="the repos file: grade what it names")
    p.add_argument("--rules", type=Path, help="other rules than the ones pubfleet ships")
    p.add_argument("--replay", type=Path,
                   help="read recorded responses from this file instead of the network")
    p.add_argument("--record", type=Path,
                   help="also keep every response in this file, for --replay")
    p = commands.add_parser("board-publish", help="keep a new board.json in storage, if a fact or "
                                                  "a grade changed, from a GitHub Actions job")
    p.add_argument("--url", required=True, help="the storage service's address")
    p.add_argument("--tenant", required=True, help="the storage tenant whose board head it moves")
    p.add_argument("--file", type=Path, default=Path("site/board.json"), metavar="FILE",
                   help="the board (default: site/board.json)")
    p = commands.add_parser("state", help="check a state repository's state.json, or make a "
                                          "repos file from it")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true",
                      help="check its shape, that each repository exists, and each protected one's block")
    what.add_argument("--repos-for", choices=("board", "govern", "deploy"), metavar="ROLE",
                      help="print the repos file for a role, board or govern")
    what.add_argument("--discover", action="store_true",
                      help="add the owner's repositories the file lacks (on the board, protect "
                           "where their pubrules.json says how, not governed), and print how many")
    p.add_argument("--body", type=Path, metavar="PATH",
                   help="with --discover: write a pull request's description there")
    p.add_argument("file", nargs="?", type=Path, default=Path("state.json"), metavar="FILE")
    p = commands.add_parser("merges", help="does a green pull request in the repository this runs in merge by "
                                           "itself? Exits 1, printing why, when a person merges it")
    p.add_argument("--queue", choices=("true", "false"), default="false",
                   help="the repository's queue in the state file")
    p.add_argument("--automerge", metavar="JSON", default="{}", help="the state file's automerge block")
    p = commands.add_parser("variables", help="keep repositories' GitHub variables to the values "
                                              "a state file gives them")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true",
                      help="change nothing: print how each differs, and fail when one does")
    what.add_argument("--apply", action="store_true",
                      help="set those that differ, then run each changed repository's deploy workflow")
    p.add_argument("--state", type=Path, default=Path("state.json"), metavar="FILE",
                   help="the state file (default: state.json)")
    p.add_argument("--repos", dest="repos_file", type=Path, metavar="FILE",
                   help="the repos file: act on those it lists that the state gives variables")
    p.add_argument("repos", nargs="*", metavar="REPO",
                   help="NAME or OWNER/NAME; by default every repository the state gives variables")
    p = commands.add_parser("runners", help="keep the organization variable CI_RUNS_ON, where its private "
                                            "repositories' CI runs, to a state file's ci block")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true",
                      help="change nothing: print how it differs, and fail when it does")
    what.add_argument("--apply", action="store_true", help="set it where it differs")
    p.add_argument("--month", metavar="YYYY-MM", help="the month whose Actions use it says (default: this one)")
    p.add_argument("--state", type=Path, default=Path("state.json"), metavar="FILE",
                   help="the state file (default: state.json)")
    p = commands.add_parser("sla", help="derive what a state file's SLA block gives: the senders' "
                                         "settings, the uptime checks, the variables and the budget")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--derive", action="store_true",
                      help="print it all as JSON, which the monitoring repository's collector splits into selections")
    what.add_argument("--budget", action="store_true",
                      help="print what it spends of Cloud Monitoring's free tiers, failing past one")
    p.add_argument("--state", type=Path, default=Path("state.json"), metavar="FILE",
                   help="the state file (default: state.json)")
    p.add_argument("--replicas", action="append", default=[], metavar="SERVICE/SENDER=N",
                   help="how many of a sender run at once, for the budget (default 1 each)")
    p.add_argument("--offline", action="store_true",
                   help="read no pubrules.json: every service with an uptime tier needs an address")
    p = commands.add_parser("cycles", help="fail on a dependency cycle among the listed "
                                           "repositories, test time included")
    p.add_argument("--repos", type=Path, metavar="FILE", required=True,
                   help="the repos file: read every repository it lists")
    p.add_argument("--replay", type=Path,
                   help="read recorded responses from this file instead of the network")
    p.add_argument("--record", type=Path,
                   help="also keep every response in this file, for --replay")
    p = commands.add_parser("waves", help="the next wave of the night's releases: every due repository "
                                          "whose dependencies are none of them due")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--next", action="store_true", help="the next wave (the only one there is)")
    what.add_argument("--scope", metavar="PACKAGE", help="print the repository a wave of this package has to look at")
    p.add_argument("--repos", type=Path, metavar="FILE", required=True, help="the repos file")
    p.add_argument("--ready", type=Path, metavar="DIR",
                   help="with --next: the reports of `pubrel ready`, one JSON file per repository")
    p.add_argument("--only", metavar="PACKAGE", default="", help="a wave of this package alone, with the versions its "
                                                                 "lock names; exits 1, saying why, when it is not due")
    p.add_argument("--wave", type=Path, metavar="FILE", help="the approved wave's packages, each with its commit and what "
                                                             "became of it: find that wave's next tier")
    p.add_argument("--out", type=Path, metavar="FILE", help="write the wave here (default: print it)")
    p.add_argument("--replay", type=Path, help="read recorded responses from this file instead of the network")
    p.add_argument("--record", type=Path, help="also keep every response in this file, for --replay")
    p = commands.add_parser("pubrules-api", help="check the installed pubrules.api is the one "
                                                 "pubfleet was tested on")
    p.add_argument("--check", action="store_true", required=True,
                   help="fail on a name it lacks or a shape that differs")
    p = commands.add_parser("floors", help="check, add to or prune the fleet's advisory floors file, "
                                           "which pubrules floors apply reads")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true",
                      help="fail on a file pubrules would refuse, or a floor lower than --base's")
    what.add_argument("--propose", type=Path, metavar="ADVISORIES",
                      help="add these advisories as floors, raising a floor their fix is above")
    what.add_argument("--expired", action="store_true",
                      help="list the floors no locked copy in --repos is below")
    what.add_argument("--advisories", type=Path, metavar="OUT",
                      help="ask OSV about every copy locked in --repos; write those that may propose a floor to OUT")
    p.add_argument("--base", type=Path, metavar="FILE",
                   help="with --check: the file on the base branch, which no floor may go below")
    p.add_argument("--today", metavar="YYYY-MM-DD", help="with --propose: the added date (default: today)")
    p.add_argument("--write", action="store_true", help="with --expired: also remove them from the file")
    p.add_argument("--ready", action="store_true",
                   help="with --advisories: leave out one whose fix is too new for pubrules to take yet")
    p.add_argument("--repos", nargs="+", type=Path, default=[], metavar="DIR",
                   help="with --expired or --advisories: every governed repository with lock files, checked out")
    p.add_argument("file", nargs="?", type=Path, default=Path("floors.json"), metavar="FILE",
                   help="the floors file (default: floors.json)")
    p = commands.add_parser("heal", help="raise the repository this runs in to the advisory floors, and repair by "
                                         "the healing rules what an update alone can't raise")
    p.add_argument("use", choices=["floors"])
    p.add_argument("file", type=Path, metavar="FLOORS", help="the fleet's floors file")
    p.add_argument("--rules", type=Path, metavar="FILE", help="the healing rules (none: nothing is repaired)")
    p.add_argument("--no-trial", action="store_true", help="make no repair a person must merge (mode propose)")
    p.add_argument("--out", type=Path, metavar="FILE", help="also write what was repaired and left, by cause, as JSON")
    commands.add_parser("in-step", help="merge origin/main into the pull request's branch checked out here, once the "
                                        "nightly has moved main's versions, settling what conflicts in versions alone")
    p = commands.add_parser("healing", help="check a state repository's healing rules, or keep its issues for causes without one")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="fail on a rule the nightly can't use")
    what.add_argument("--issues", type=Path, metavar="TOLD",
                      help="open, update and close an issue for each cause without a rule, from what the nightly's jobs told")
    p.add_argument("--repo", metavar="OWNER/NAME", help="with --issues: the repository the issues are in, a private one")
    p.add_argument("--governed", type=json.loads, default=[], metavar="JSON", help="with --issues: the repositories the run governs")
    p.add_argument("--passes", choices=["all", "security", "updates"], default="all",
                   help="with --issues: the passes the run made; what it did not look at keeps its issues")
    p.add_argument("file", nargs="?", type=Path, default=Path("healing.json"), metavar="FILE",
                   help="the rules file (default: healing.json)")
    p = commands.add_parser("nightly-causes", help="name why the nightly's update of a repository failed, as JSON")
    p.add_argument("--repo", required=True, metavar="OWNER/NAME")
    p.add_argument("--commit", default="", metavar="SHA", help="the commit whose runs failed (none: the nightly's own job did)")
    p.add_argument("--where", choices=["pr", "main"], default="pr", help="where the commit is")
    p.add_argument("--pr", default="", metavar="N", help="the pull request's number")
    p.add_argument("--result", type=Path, metavar="FILE", help="what `pubrules nightly --result` wrote")
    p.add_argument("--stopped", action="store_true", help="the nightly's own job in the repository stopped")
    p = commands.add_parser("fleet-runs", help="check a state repository's fleet-runs.json, the "
                                               "fleet-wide runs a control plane starts on a schedule")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true",
                      help="fail on a file a control plane can't start runs from")
    what.add_argument("--set", metavar="NAME", help="change when the run NAME starts, and write the file back")
    p.add_argument("--at", metavar="HH:MM,...", help="with --set: its times of day, UTC")
    p.add_argument("--days", metavar="DAY,...", help="with --set: mon .. sun, or every")
    p.add_argument("--late-after", type=int, metavar="MINUTES", help="with --set: how late it may still start")
    p.add_argument("--owner", help="also fail on a workflow of another owner")
    p.add_argument("--workflows", type=Path, metavar="DIR",
                   help="also fail on a workflow at DIR/OWNER/REPO/PATH that can't be dispatched with its inputs")
    p.add_argument("file", nargs="?", type=Path, default=Path("fleet-runs.json"), metavar="FILE",
                   help="the fleet-runs file (default: fleet-runs.json)")
    p = commands.add_parser("third-party", help="report what the third-party versions a pull request brings "
                                                "can do that the ones they replace could not")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--locks", nargs=2, type=Path, metavar=("BASE", "HEAD"),
                      help="two checkouts: write the versions HEAD's locks have and BASE's don't to --out")
    what.add_argument("--read", type=Path, metavar="FILE",
                      help="what --locks wrote: fetch and read each version, and write summary.md and report.json to --out")
    what.add_argument("--told", type=Path, metavar="ZIP",
                      help="a third-party-report artifact: print what it says, for the nightly's message, as a line of JSON")
    p.add_argument("--out", type=Path, help="the file --locks writes, or the directory --read does")
    p.add_argument("--minutes", type=float, default=15, metavar="M",
                   help="with --read: how long it may take; what it didn't reach is not read (default: 15)")
    p.add_argument("--repo", metavar="OWNER/NAME", help="with --told: whose report it is")
    p.add_argument("--pr", type=int, metavar="N", help="with --told: the pull request it is on")
    p.add_argument("--run", type=int, metavar="ID", help="with --told: the workflow run that wrote it")
    p = commands.add_parser("freshness",
                            help="report which pinned pubrules and standard each repository meets")
    p.add_argument("--json", action="store_true", help="JSON rows instead of a Markdown table")
    p.add_argument("--repos", type=Path, metavar="FILE",
                   help="report the repositories this repos file governs, checked out in DIR")
    p.add_argument("dirs", nargs="*", metavar="DIR", type=Path)
    return parser


def floors(args: argparse.Namespace) -> int:
    from . import floors as f  # noqa: PLC0415
    path = confined(args.file, "the floors file")
    if args.check:
        return f.check(path, confined(args.base, "the --base file") if args.base else None)
    if args.propose:
        return f.propose(path, confined(args.propose, "the advisories file"), f.today(args.today))
    if not args.repos:
        which = "--advisories" if args.advisories else "--expired"
        sys.exit(f"pubfleet floors: {which} takes --repos, every governed repository checked out")
    repos = [confined(r, "a --repos directory") for r in args.repos]
    if args.advisories:
        return f.ask(path, confined(args.advisories, "the --advisories file"), repos, ready=args.ready)
    return f.expired(path, repos, args.write)


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0911 - one branch per command
    p = parser()
    args = p.parse_args(argv)
    if args.command == "sla":
        from .sla import run as sla  # noqa: PLC0415
        return sla(confined(args.state, "the state file"), "budget" if args.budget else "derive",
                   args.replicas, args.offline)
    if args.command == "waves":
        from .waves import run as waves, scope  # noqa: PLC0415
        repos = confined(args.repos, "the --repos file")
        replay = confined(args.replay, "the --replay file") if args.replay else None
        record = confined(args.record, "the --record file") if args.record else None
        if args.scope is not None:
            if args.ready or args.out or args.only or args.wave:
                p.error("--scope takes no --ready, --only, --wave or --out")
            return scope(repos, args.scope, replay, record)
        if args.ready is None:
            p.error("--next needs --ready DIR")
        if args.only and args.wave:
            p.error("--only and --wave don't go together: a wave's list says what is in it")
        return waves(repos, confined(args.ready, "the --ready directory"),
                     confined(args.out, "the --out file") if args.out else None, replay, record, args.only,
                     confined(args.wave, "the --wave file") if args.wave else None)
    if args.command == "cycles":
        from .cycles import run as cycles  # noqa: PLC0415
        return cycles(confined(args.repos, "the --repos file"),
                      confined(args.replay, "the --replay file") if args.replay else None,
                      confined(args.record, "the --record file") if args.record else None)
    if args.command == "pubrules-api":
        from .pubrules_api import check  # noqa: PLC0415
        return check()
    if args.command == "floors":
        return floors(args)
    if args.command == "heal":
        from .heal_floors import USES as FLOORS  # noqa: PLC0415
        from .heal_floors import run as heal  # noqa: PLC0415
        from .nightly_causes import USES as NIGHTLY  # noqa: PLC0415
        return heal(Path(), confined(args.file, "the floors file"),
                    confined(args.rules, "the --rules file") if args.rules else None, not args.no_trial,
                    confined(args.out, "the --out file") if args.out else None, FLOORS | NIGHTLY)
    if args.command == "in-step":
        from .in_step import run as in_step  # noqa: PLC0415
        return in_step(Path())
    if args.command == "healing":
        from .heal_floors import USES as FLOORS  # noqa: PLC0415
        from .nightly_causes import USES as NIGHTLY  # noqa: PLC0415
        USES = FLOORS | NIGHTLY
        from .healing import check as healing  # noqa: PLC0415
        if args.issues:
            from .github import GitHub  # noqa: PLC0415
            from .healing_issues import run as issues  # noqa: PLC0415
            if not args.repo:
                print("pubfleet healing: --issues needs --repo", file=sys.stderr)
                return 2
            issues(confined(args.issues, "the --issues directory"), confined(args.file, "the rules file"),
                   args.repo, set(args.governed), USES, GitHub(),
                   frozenset({"security": NIGHTLY, "updates": FLOORS}.get(args.passes, ())))
            return 0
        return healing(confined(args.file, "the rules file"), USES)
    if args.command == "nightly-causes":
        from .github import GitHub  # noqa: PLC0415
        from .nightly_causes import run as nightly_causes  # noqa: PLC0415
        return nightly_causes(GitHub(), args.repo, args.commit, args.where, args.pr,
                              confined(args.result, "the --result file") if args.result else None, args.stopped)
    if args.command == "fleet-runs":
        from .fleet_runs import change, check as fleet_runs  # noqa: PLC0415
        if args.set:
            split = (lambda v: v.split(",") if v is not None else None)  # noqa: E731
            return change(confined(args.file, "the fleet-runs file"), args.set, split(args.at), split(args.days),
                          args.late_after)
        return fleet_runs(confined(args.file, "the fleet-runs file"), args.owner,
                          confined(args.workflows, "the --workflows directory") if args.workflows else None)
    if args.command == "third-party":
        if args.told:
            if not (args.repo and args.pr and args.run):
                sys.exit("pubfleet: third-party --told takes --repo, --pr and --run")
            from .third_party_told import told  # noqa: PLC0415
            print(json.dumps(told(confined(args.told, "the --told file"), args.repo, args.pr, args.run)))
            return 0
        if not args.out:
            sys.exit("pubfleet: third-party --locks and --read take --out")
        from .third_party import write_locks, write_report  # noqa: PLC0415
        out = confined(args.out, "the --out path")
        if args.read:
            return write_report(confined(args.read, "the --read file"), out, args.minutes)
        base, head = (confined(one, "a --locks directory") for one in args.locks)
        return write_locks(base, head, out)
    if args.command == "freshness":
        from .freshness import freshness  # noqa: PLC0415
        repos_file = confined(args.repos, "the --repos file") if args.repos else None
        return freshness(args.dirs, args.json, repos_file)
    if args.command == "runners":
        from .runners import month  # noqa: PLC0415
        from .runners import run as runners  # noqa: PLC0415
        return runners(confined(args.state, "the state file"), args.apply, today=month(args.month))
    if args.command == "variables":
        from .variables import run as variables  # noqa: PLC0415
        if args.repos_file and args.repos:
            sys.exit("pubfleet variables: --repos takes the place of naming them")
        repos_file = confined(args.repos_file, "the --repos file") if args.repos_file else None
        return variables(confined(args.state, "the state file"), args.repos, args.apply, repos_file)
    if args.command == "merges":
        from .merging import run as merges  # noqa: PLC0415
        try:
            return merges(args.queue == "true", args.automerge)
        except (OSError, ValueError) as e:
            print(f"pubfleet merges: {e}", file=sys.stderr)
            return 2
    if args.command == "state":
        from .state import check, repos_for  # noqa: PLC0415
        if args.repos_for:
            return repos_for(confined(args.file, "the state file"), args.repos_for)
        if args.discover:
            from .discover import run as discover  # noqa: PLC0415
            return discover(confined(args.file, "the state file"),
                            confined(args.body, "the body file") if args.body else None)
        return check(confined(args.file, "the state file"))
    if args.command == "board-publish":
        from .board_publish import run as publish  # noqa: PLC0415
        return publish(args.url, args.tenant, confined(args.file, "the --file file"))
    from .board import run as board  # noqa: PLC0415
    files = {name: confined(path, f"the --{name} file") if path else None
             for name, path in (("rules", args.rules), ("replay", args.replay),
                                ("record", args.record), ("repos", args.repos))}
    return board(confined(args.out, "the --out directory"),
                 files["rules"], files["replay"], files["record"], files["repos"])


if __name__ == "__main__":
    sys.exit(main())
