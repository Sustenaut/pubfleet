"""pubfleet's command line, built with pubcli: `pubfleet --help` lists the commands a person or an
LLM runs, and `pubfleet --describe` every command, with what it takes, writes and is for.

Each reads GitHub through `gh`, with a token the command's help names, and judges by the pubrules
installed beside it. What one of these prints for another program to read, in CI, is one line of
plain JSON or a bare number with no schema beside it: a workflow puts it in GITHUB_OUTPUT as it is."""

from __future__ import annotations

import functools
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pubcli import Command, Context, Program, Unavailable, UsageError, redact
from pubrules.api import confined

from . import __version__, notes

# Who a command is for (pubcli's RULES.md, CLI-02): most are steps of a workflow.
ANYONE, MACHINE = ("person", "llm"), ("machine",)
ROLES = ("board", "govern", "deploy")

program = Program(
    "pubfleet", __version__, summary="What a control plane runs across many repositories.",
    examples=["pubfleet state check", "pubfleet fleet-runs set updates --at 03:10,15:10"],
    docs="https://github.com/Sustenaut/pubfleet#readme", issues="https://github.com/Sustenaut/pubfleet/issues")


def command(path: str, **kw: Any) -> Callable[[Callable[[Context], int | None]], Command]:
    """`program.command`, whose handler keeps to `-q` and says of a service that didn't answer that
    it didn't, and not that pubfleet has a bug."""
    made = program.command(path, **kw)

    def take(handler: Callable[[Context], int | None]) -> Command:
        @functools.wraps(handler)
        def run(ctx: Context) -> int | None:
            notes.quiet = ctx.verbosity == 0
            try:
                return handler(ctx)
            except Exception as e:
                from integrations.calls import IntegrationError  # noqa: PLC0415 - only when something failed
                if isinstance(e, IntegrationError):
                    raise Unavailable(str(e)) from e
                raise
        return made(run)
    return take


def at(path: str | Path, what: str) -> Path:
    """`path`, resolved, where pubrules lets a command read and write."""
    try:
        return confined(path, what)
    except SystemExit as refused:
        raise UsageError(str(refused.code).removeprefix("pubrules: ")) from None


def maybe(path: str | None, what: str) -> Path | None:
    return at(path, what) if path else None


def many(text: str | None) -> list[str] | None:
    return text.split(",") if text is not None else None


def no_check(ctx: Context) -> None:
    """Refuse `--check` where the answer is only known once the work is done."""
    if ctx.args.check:
        raise UsageError(f"{ctx.command} takes no --check: what would change is only known once it is done. "
                         "Run it in a clone of its own")


def replayed(made: Command) -> None:
    made.option("--replay", metavar="FILE", help="read recorded responses from this file instead of the network")
    made.option("--record", metavar="FILE", help="also keep every response in this file, for --replay")


def state_file(made: Command) -> None:
    made.option("--state", metavar="FILE", default="state.json", help="the state file (default: state.json)")


# The board


@command("board", help="Grade every listed repository A to E into board.json and a static index.html.", audience=MACHINE,
         examples=["pubfleet board --output site --repos repos.json"],
         variables={"GITHUB_TOKEN": "reads the repositories (or GH_TOKEN)", "SONAR_TOKEN": "reads private SonarQube Cloud projects"})
def board(ctx: Context) -> int:
    from .board import run  # noqa: PLC0415
    a = ctx.args
    return run(at(a.output, "the --output directory"), maybe(a.rules, "the --rules file"), maybe(a.replay, "the --replay file"),
               maybe(a.record, "the --record file"), at(a.repos, "the --repos file"))


board.option("-o", "--output", metavar="DIR", required=True, help="the directory to write them to")
board.option("--repos", metavar="FILE", required=True, help="the repos file: grade what it names")
board.option("--rules", metavar="FILE", help="other rules than the ones pubfleet ships")
replayed(board)


@command("board-publish", help="Keep a new board.json in storage, if a fact or a grade changed, from a GitHub Actions job.",
         audience=MACHINE, writes="remote", examples=["pubfleet board-publish --url URL --tenant TENANT --yes"])
def board_publish(ctx: Context) -> int:
    from .board_publish import run  # noqa: PLC0415
    return run(ctx.args.url, ctx.args.tenant, at(ctx.args.file, "the --file file"), ctx.confirm)


board_publish.option("--url", metavar="URL", required=True, help="the storage service's address")
board_publish.option("--tenant", metavar="TENANT", required=True, help="the storage tenant whose board head it moves")
board_publish.option("--file", metavar="FILE", default="site/board.json", help="the board (default: site/board.json)")


# The state file

program.group("state", help="A state repository's state.json.")


@command("state check", help="Check the state file's shape, that each repository exists, and each protected one's block.",
         audience=ANYONE, examples=["pubfleet state check"])
def state_check(ctx: Context) -> int:
    from .state import check  # noqa: PLC0415
    return check(at(ctx.args.file or "state.json", "the state file"))


@command("state repos", help="Print the repos file for a role, as one line of JSON.", audience=ANYONE,
         examples=["pubfleet state repos govern"])
def state_repos(ctx: Context) -> int:
    from .state import repos_for  # noqa: PLC0415
    if ctx.args.role not in ROLES:
        raise UsageError(f"ROLE is one of {', '.join(ROLES)}, not {ctx.args.role!r}")
    return repos_for(at(ctx.args.file or "state.json", "the state file"), ctx.args.role)


state_repos.operand("role", metavar="ROLE", help="board, govern or deploy")


@command("state discover", help="Add the owner's repositories the file lacks (on the board, protect where their "
                                "pubrules.json says how, not governed), and print how many.",
         audience=MACHINE, writes="local", examples=["pubfleet state discover --body body.md"])
def state_discover(ctx: Context) -> int:
    from .discover import run  # noqa: PLC0415
    return run(at(ctx.args.file or "state.json", "the state file"), maybe(ctx.args.body, "the --body file"), look=ctx.args.check)


state_discover.option("--body", metavar="FILE", help="write a pull request's description there")
for one in (state_check, state_repos, state_discover):
    one.operand("file", optional=True, metavar="FILE", help="the state file (default: state.json)")


# What GitHub holds, kept to the state file


def kept(ctx: Context, question: str, converge: Callable[[bool], tuple[bool, bool]]) -> int:
    """Show how it differs, ask, and set it. `--yes` goes straight to setting it, which shows it too."""
    if ctx.dry_run or not ctx.args.yes:
        differs, failed = converge(False)
        if not differs or not ctx.confirm(question):
            return int(failed)
    return int(converge(True)[1])


program.group("variables", help="Repositories' GitHub variables, against the values a state file gives them.")


def compared(found: tuple[bool, bool]) -> int:
    """1 when something differs. What could not be compared at all is another failure than that."""
    differs, failed = found
    if failed:
        raise Unavailable("not everything could be compared with the state; what it printed says why")
    return int(differs)


def variables_of(ctx: Context) -> Callable[[bool], tuple[bool, bool]]:
    from .variables import run  # noqa: PLC0415
    a = ctx.args
    if a.repos_file and a.repos:
        raise UsageError("--repos takes the place of naming them")
    return lambda apply: run(at(a.state, "the state file"), a.repos, apply, maybe(a.repos_file, "the --repos file"))


@command("variables check", help="Print how each variable differs from the state, and end with 1 when one does.", audience=MACHINE,
         examples=["pubfleet variables check"])
def variables_check(ctx: Context) -> int:
    return compared(variables_of(ctx)(False))


@command("variables set", help="Set the variables that differ, then run each changed repository's deploy workflow.", audience=MACHINE,
         writes="remote", examples=["pubfleet variables set --yes"])
def variables_set(ctx: Context) -> int:
    return kept(ctx, "Set these variables, and run the deploy workflows?", variables_of(ctx))


for one in (variables_check, variables_set):
    state_file(one)
    one.option("--repos", dest="repos_file", metavar="FILE",
               help="the repos file: act on those it lists that the state gives variables")
    one.operand("repos", many=True, optional=True, metavar="REPO",
                help="NAME or OWNER/NAME; by default every repository the state gives variables")

program.group("runners", help="The organization variable CI_RUNS_ON, where its private repositories' CI runs.")


def runners_of(ctx: Context) -> Callable[[bool], tuple[bool, bool]]:
    from .runners import month, run  # noqa: PLC0415
    when = month(ctx.args.month)
    return lambda apply: run(at(ctx.args.state, "the state file"), apply, today=when)


@command("runners check", help="Print how CI_RUNS_ON differs from the state file's ci block, and end with 1 when it does.",
         audience=MACHINE, examples=["pubfleet runners check"])
def runners_check(ctx: Context) -> int:
    return compared(runners_of(ctx)(False))


@command("runners set", help="Set CI_RUNS_ON where it differs from the state file's ci block.", audience=MACHINE, writes="remote",
         examples=["pubfleet runners set --yes"])
def runners_set(ctx: Context) -> int:
    return kept(ctx, "Set CI_RUNS_ON?", runners_of(ctx))


for one in (runners_check, runners_set):
    state_file(one)
    one.option("--month", metavar="YYYY-MM", help="the month whose Actions use it says (default: this one)")

program.group("sla", help="What a state file's SLA block gives.")


def sla(ctx: Context, what: str) -> int:
    from .sla import run  # noqa: PLC0415
    return run(at(ctx.args.state, "the state file"), what, ctx.args.replicas, getattr(ctx.args, "offline", False))


@command("sla derive", help="Print the senders' settings, the uptime checks, the variables and the budget as JSON, which the "
                            "monitoring repository's collector splits into selections.", audience=MACHINE)
def sla_derive(ctx: Context) -> int:
    return sla(ctx, "derive")


@command("sla budget", help="Print what the block spends of Cloud Monitoring's free tiers, and end with 1 past one.", audience=MACHINE)
def sla_budget(ctx: Context) -> int:
    return sla(ctx, "budget")


sla_derive.option("--offline", action="store_true",
                  help="read no pubrules.json: every service with an uptime tier needs an address")
for one in (sla_derive, sla_budget):
    state_file(one)
    one.option("--replicas", action="append", default=[], metavar="SERVICE/SENDER=N",
               help="how many of a sender run at once, for the budget (default: 1 each)")


# Releases


@command("merges", help="Does a green pull request in the repository this runs in merge by itself? Ends with 1, printing "
                        "why, when a person merges it.", audience=MACHINE)
def merges(ctx: Context) -> int:
    from .merging import run  # noqa: PLC0415
    if ctx.args.queue not in ("true", "false"):
        raise UsageError(f"--queue is true or false, not {ctx.args.queue!r}")
    return run(ctx.args.queue == "true", ctx.args.automerge)


merges.option("--queue", metavar="BOOL", default="false", help="the repository's queue in the state file: true or false (default)")
merges.option("--automerge", metavar="JSON", default="{}", help="the state file's automerge block")


@command("cycles", help="Fail on a dependency cycle among the listed repositories, test time included.", audience=MACHINE)
def cycles(ctx: Context) -> int:
    from .cycles import run  # noqa: PLC0415
    a = ctx.args
    return run(at(a.repos, "the --repos file"), maybe(a.replay, "the --replay file"), maybe(a.record, "the --record file"))


program.group("waves", help="The waves the night's releases go in.")


@command("waves next", help="Find the next wave: every due repository whose dependencies are none of them due.", audience=MACHINE,
         examples=["pubfleet waves next --repos repos.json --ready ready --output wave.json"])
def waves_next(ctx: Context) -> int:
    from .waves import run  # noqa: PLC0415
    a = ctx.args
    if a.only and a.wave:
        raise UsageError("--only and --wave don't go together: a wave's list says what is in it")
    return run(at(a.repos, "the --repos file"), at(a.ready, "the --ready directory"),
               None if a.output == "-" else at(a.output, "the --output file"), maybe(a.replay, "the --replay file"),
               maybe(a.record, "the --record file"), a.only, maybe(a.wave, "the --wave file"))


waves_next.option("--ready", metavar="DIR", required=True, help="the reports of `pubrel ready`, one JSON file per repository")
waves_next.option("--only", metavar="PACKAGE", default="", help="a wave of this package alone, with the versions its lock names; "
                                                                "ends with 1, saying why, when it is not due")
waves_next.option("--wave", metavar="FILE", help="the approved wave's packages, each with its commit and what became of it: find "
                                                 "that wave's next tier")
waves_next.output()


@command("waves scope", help="Print the repository a wave of this package has to look at, as one line of JSON.", audience=MACHINE,
         examples=["pubfleet waves scope pubrel --repos repos.json"])
def waves_scope(ctx: Context) -> int:
    from .waves import scope  # noqa: PLC0415
    a = ctx.args
    return scope(at(a.repos, "the --repos file"), a.package, maybe(a.replay, "the --replay file"), maybe(a.record, "the --record file"))


waves_scope.operand("package", metavar="PACKAGE", help="the package")
for one in (cycles, waves_next, waves_scope):
    one.option("--repos", metavar="FILE", required=True, help="the repos file")
    replayed(one)


# What the nightly repairs

program.group("floors", help="The fleet's advisory floors file, which `pubrules floors apply` reads.")


def floors_file(ctx: Context) -> Path:
    return at(ctx.args.file or "floors.json", "the floors file")


def checkouts(ctx: Context) -> list[Path]:
    return [at(one, "a --checkout directory") for one in ctx.args.checkout]


@command("floors check", help="Fail on a file pubrules would refuse, or a floor lower than --base's.", audience=ANYONE,
         examples=["pubfleet floors check"])
def floors_check(ctx: Context) -> int:
    from .floors import check  # noqa: PLC0415
    return check(floors_file(ctx), maybe(ctx.args.base, "the --base file"))


floors_check.option("--base", metavar="FILE", help="the file on the base branch, which no floor may go below")


@command("floors propose", help="Add these advisories as floors, raising a floor their fix is above.", audience=MACHINE, writes="local",
         examples=["pubfleet floors propose advisories.json"])
def floors_propose(ctx: Context) -> int:
    from .floors import propose, today  # noqa: PLC0415
    return propose(floors_file(ctx), at(ctx.args.advisories, "the advisories file"), today(ctx.args.today), look=ctx.args.check)


floors_propose.operand("advisories", metavar="ADVISORIES", help="the advisories, as `pubfleet floors advisories` writes them")
floors_propose.option("--today", metavar="YYYY-MM-DD", help="the added date (default: today)")


@command("floors prune", help="Take out the floors no locked copy in the checkouts is below, and print them.", audience=MACHINE,
         writes="local", examples=["pubfleet floors prune --checkout repos/one --checkout repos/two"])
def floors_prune(ctx: Context) -> int:
    from .floors import prune  # noqa: PLC0415
    return prune(floors_file(ctx), checkouts(ctx), look=ctx.args.check)


@command("floors advisories", help="Ask OSV about every copy locked in the checkouts, and write the advisories that may propose a floor.",
         audience=MACHINE, examples=["pubfleet floors advisories --output found.json --checkout repos/one"])
def floors_advisories(ctx: Context) -> int:
    from .floors import ask  # noqa: PLC0415
    return ask(floors_file(ctx), at(ctx.args.output, "the --output file"), checkouts(ctx), ready=ctx.args.ready)


floors_advisories.option("-o", "--output", metavar="FILE", required=True, help="the file to write them to")
floors_advisories.option("--ready", action="store_true", help="leave out one whose fix is too new for pubrules to take yet")
for one in (floors_prune, floors_advisories):
    one.option("--checkout", action="append", required=True, metavar="DIR",
               help="a governed repository with lock files, checked out; give every one (may repeat)")
for one in (floors_check, floors_propose, floors_prune, floors_advisories):
    one.operand("file", optional=True, metavar="FILE", help="the floors file (default: floors.json)")

program.group("heal", help="Repairs of the repository this runs in.")


@command("heal floors", help="Raise the repository this runs in to the advisory floors, and repair by the healing rules what an "
                             "update alone can't raise. It takes no --check.", audience=MACHINE, writes="local",
         examples=["pubfleet heal floors floors.json --rules healing.json"])
def heal_floors(ctx: Context) -> int:
    from .heal_floors import USES as FLOORS  # noqa: PLC0415
    from .heal_floors import run  # noqa: PLC0415
    from .nightly_causes import USES as NIGHTLY  # noqa: PLC0415
    no_check(ctx)
    a = ctx.args
    return run(Path(), at(a.floors, "the floors file"), maybe(a.rules, "the --rules file"), not a.no_trial,
               maybe(a.output, "the --output file"), FLOORS | NIGHTLY)


heal_floors.operand("floors", metavar="FLOORS", help="the fleet's floors file")
heal_floors.option("--rules", metavar="FILE", help="the healing rules (none: nothing is repaired)")
heal_floors.option("--no-trial", action="store_true", help="make no repair a person must merge (mode propose)")
heal_floors.option("-o", "--output", metavar="FILE", help="also write what was repaired and left, by cause, as JSON")


@command("in-step", help="Merge origin/main into the pull request's branch checked out here, once the nightly has moved main's "
                         "versions, settling what conflicts in versions alone. It takes no --check.", audience=MACHINE, writes="local")
def in_step(ctx: Context) -> int:
    from .in_step import run  # noqa: PLC0415
    no_check(ctx)
    return run(Path())


program.group("healing", help="A state repository's healing rules.")


@command("healing check", help="Fail on a rule the nightly can't use.", audience=ANYONE, examples=["pubfleet healing check"])
def healing_check(ctx: Context) -> int:
    from .heal_floors import USES as FLOORS  # noqa: PLC0415
    from .healing import check  # noqa: PLC0415
    from .nightly_causes import USES as NIGHTLY  # noqa: PLC0415
    return check(at(ctx.args.file or "healing.json", "the rules file"), FLOORS | NIGHTLY)


@command("healing issues", help="Open, update and close an issue for each cause without a rule, from what the nightly's jobs told.",
         audience=MACHINE, writes="remote", examples=["pubfleet healing issues told --repo OWNER/NAME --yes"])
def healing_issues(ctx: Context) -> int:
    from .github import GitHub  # noqa: PLC0415
    from .heal_floors import USES as FLOORS  # noqa: PLC0415
    from .healing_issues import run, shown  # noqa: PLC0415
    from .nightly_causes import USES as NIGHTLY  # noqa: PLC0415
    a, github = ctx.args, GitHub()

    def keep(ask: Callable[..., Any]) -> None:
        run(at(a.told, "the TOLD directory"), at(a.file or "healing.json", "the rules file"), a.repo, set(a.governed),
            FLOORS | NIGHTLY, ask, frozenset({"security": NIGHTLY, "updates": FLOORS}.get(a.passes, ())))

    if ctx.dry_run or not a.yes:
        keep(shown(github))
        if not ctx.confirm(f"Change these issues in {a.repo}?"):
            return 0
    keep(github)
    return 0


healing_issues.operand("told", metavar="TOLD", help="the directory of what the nightly's jobs told")
healing_issues.option("--repo", metavar="OWNER/NAME", required=True, help="the repository the issues are in, a private one")
healing_issues.option("--governed", type=json.loads, default=[], metavar="JSON", help="the repositories the run governs")
healing_issues.option("--passes", choices=["all", "security", "updates"], default="all", metavar="PASSES",
                      help="the passes the run made, all, security or updates; what it did not look at keeps its issues")
for one in (healing_check, healing_issues):
    one.operand("file", optional=True, metavar="FILE", help="the rules file (default: healing.json)")


@command("nightly-causes", help="Name why the nightly's update of a repository failed, as JSON.", audience=MACHINE)
def nightly_causes(ctx: Context) -> int:
    from .github import GitHub  # noqa: PLC0415
    from .nightly_causes import run  # noqa: PLC0415
    a = ctx.args
    return run(GitHub(), a.repo, a.commit, a.where, a.pr, maybe(a.result, "the --result file"), a.stopped)


nightly_causes.option("--repo", required=True, metavar="OWNER/NAME", help="the repository")
nightly_causes.option("--commit", default="", metavar="SHA", help="the commit whose runs failed (none: the nightly's own job did)")
nightly_causes.option("--where", choices=["pr", "main"], default="pr", metavar="WHERE", help="where the commit is, pr or main")
nightly_causes.option("--pr", default="", metavar="N", help="the pull request's number")
nightly_causes.option("--result", metavar="FILE", help="what `pubrules nightly --result` wrote")
nightly_causes.option("--stopped", action="store_true", help="the nightly's own job in the repository stopped")


# Fleet runs

program.group("fleet-runs", help="A state repository's fleet-runs.json: the fleet-wide runs a control plane starts on a schedule.")


def fleet_runs_file(ctx: Context) -> Path:
    return at(ctx.args.file or "fleet-runs.json", "the fleet-runs file")


@command("fleet-runs check", help="Fail on a file a control plane can't start runs from.", audience=ANYONE,
         examples=["pubfleet fleet-runs check"])
def fleet_runs_check(ctx: Context) -> int:
    from .fleet_runs import check  # noqa: PLC0415
    return check(fleet_runs_file(ctx), ctx.args.owner, maybe(ctx.args.workflows, "the --workflows directory"))


fleet_runs_check.option("--owner", metavar="OWNER", help="also fail on a workflow of another owner")
fleet_runs_check.option("--workflows", metavar="DIR",
                        help="also fail on a workflow at DIR/OWNER/REPO/PATH that can't be dispatched with its inputs")


@command("fleet-runs set", help="Change when a run starts, and write the file back.", audience=ANYONE, writes="local",
         examples=["pubfleet fleet-runs set updates --at 03:10,15:10", "pubfleet fleet-runs set updates --days sat,sun"])
def fleet_runs_set(ctx: Context) -> int:
    from .fleet_runs import change  # noqa: PLC0415
    a = ctx.args
    return change(fleet_runs_file(ctx), a.name, many(a.at), many(a.days), a.late_after, look=a.check)


fleet_runs_set.operand("name", metavar="NAME", help="the run")
fleet_runs_set.option("--at", metavar="HH:MM,...", help="its times of day, UTC")
fleet_runs_set.option("--days", metavar="DAY,...", help="mon .. sun, or every")
fleet_runs_set.option("--late-after", type=int, metavar="MINUTES", help="how late it may still start")
for one in (fleet_runs_check, fleet_runs_set):
    one.operand("file", optional=True, metavar="FILE", help="the fleet-runs file (default: fleet-runs.json)")


# Third-party updates

program.group("third-party", help="What the third-party versions a pull request brings can do that the ones they replace could not.")


@command("third-party locks", help="Write the versions HEAD's locks have and BASE's don't.", audience=MACHINE,
         examples=["pubfleet third-party locks base head --output moved.json"])
def third_party_locks(ctx: Context) -> int:
    from .third_party import write_locks  # noqa: PLC0415
    a = ctx.args
    return write_locks(at(a.base, "the BASE directory"), at(a.head, "the HEAD directory"), at(a.output, "the --output file"))


third_party_locks.operand("base", metavar="BASE", help="a checkout of what the pull request goes into")
third_party_locks.operand("head", metavar="HEAD", help="a checkout with the pull request in")
third_party_locks.option("-o", "--output", metavar="FILE", required=True, help="the file to write them to")


@command("third-party read", help="Fetch and read each of those versions, and write summary.md and report.json.", audience=MACHINE,
         examples=["pubfleet third-party read moved.json --output report"])
def third_party_read(ctx: Context) -> int:
    from .third_party import write_report  # noqa: PLC0415
    a = ctx.args
    return write_report(at(a.moved, "the file to read"), at(a.output, "the --output directory"), a.minutes)


third_party_read.operand("moved", metavar="FILE", help="what `pubfleet third-party locks` wrote")
third_party_read.option("-o", "--output", metavar="DIR", required=True, help="the directory to write them to")
third_party_read.option("--minutes", type=float, default=15, metavar="M",
                        help="how long it may take; what it didn't reach is not read (default: 15)")


@command("third-party told", help="Print what a third-party-report artifact says, for the nightly's message, as one line of JSON.",
         audience=MACHINE, examples=["pubfleet third-party told report.zip --repo OWNER/NAME --pr 7 --run 42"])
def third_party_told(ctx: Context) -> None:
    from .third_party_told import told  # noqa: PLC0415
    a = ctx.args
    ctx.print(json.dumps(told(at(a.zip, "the artifact"), a.repo, a.pr, a.run)))


third_party_told.operand("zip", metavar="ZIP", help="the artifact")
third_party_told.option("--repo", metavar="OWNER/NAME", required=True, help="whose report it is")
third_party_told.option("--pr", type=int, metavar="N", required=True, help="the pull request it is on")
third_party_told.option("--run", type=int, metavar="ID", required=True, help="the workflow run that wrote it")


# pubrules


@command("pubrules-api", help="Fail on a name the installed pubrules.api lacks, or a shape that differs from the one pubfleet was "
                              "tested on.", audience=MACHINE)
def pubrules_api(ctx: Context) -> int:
    from .pubrules_api import check  # noqa: PLC0415
    return check()


@command("freshness", help="Report which pinned pubrules and standard each repository meets.", audience=MACHINE,
         examples=["pubfleet freshness repos/one repos/two", "pubfleet freshness --repos repos.json repos"])
def freshness(ctx: Context) -> None:
    from .freshness import rows, show  # noqa: PLC0415
    found = rows(ctx.args.dirs, maybe(ctx.args.repos, "the --repos file"))
    if ctx.args.json:
        ctx.emit_json({"repositories": found})
    else:
        show(found)


freshness.operand("dirs", many=True, optional=True, metavar="DIR", help="each checkout; with --repos, the directory they are in")
freshness.option("--repos", metavar="FILE", help="report the repositories this repos file governs, checked out in DIR")
freshness.json()


def main(argv: list[str] | None = None) -> int:
    try:
        return program.run(argv)
    except SystemExit as stopped:  # how pubrules' library ends what it can't finish, its reason the code
        if isinstance(stopped.code, str):
            print(redact(f"pubfleet: {stopped.code}"), file=sys.stderr)
            return 1
        return stopped.code or 0


if __name__ == "__main__":
    sys.exit(main())
