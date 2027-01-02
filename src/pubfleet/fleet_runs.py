"""`pubfleet fleet-runs`: a state repository's fleet-runs.json, the fleet-wide runs a
control plane starts on a schedule (release-state's, which the convergence engine reads).

    pubfleet fleet-runs check [--owner OWNER] [--workflows DIR] [FILE]
    pubfleet fleet-runs set NAME [--at HH:MM,...] [--days DAY,...|every] [--late-after MINUTES] [FILE]

A run is one named fleet-wide transformation: a workflow the engine dispatches, the
inputs it hands it, and when. For example the nightly's two passes:

    {"version": 1,
     "runs": {"security": {"workflow": "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml",
                           "inputs": {"passes": "security"}, "at": ["01:41"],
                           "when": {"changed": ["floors.json"]}, "late_after_minutes": 240},
              "updates": {"workflow": "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml",
                          "inputs": {"passes": "updates"}, "at": ["02:41"], "late_after_minutes": 360}}}

- `workflow`: OWNER/REPO/PATH of a workflow with `workflow_dispatch`.
- `inputs`: what the dispatch hands it, strings only (GitHub's rule); optional.
- `asks` (optional): inputs that the person who starts it may fill in, each with the place its
  values come from: `{"package": "due"}` asks for one of the packages that are due, or none. The
  places are a closed set (PLACES): what a control plane knows itself, never free text. A run that
  starts by itself leaves them out, so the workflow gives each a default.
- `at`: times of day, UTC, `HH:MM`; `days` (optional, default every day) narrows them to
  `mon` .. `sun`. `when.changed`: paths in the state repository; a new commit on its main
  that changes one starts the run too. A run has `at`, `when` or both, or `by_hand`.
- `by_hand`: `true` for a run that only a person starts, with the control plane's button (a
  release wave). It has none of `at`, `days`, `when` and `late_after_minutes`: nothing waits
  for it, so it is never late.
- `late_after_minutes`: how long after a time the run may still start (5 to 1440). Past
  it that time is skipped, never run late twice; it is also less than the shortest gap
  between two times, so two times never claim one run.
- `ref` (optional): the branch the dispatch names, default the workflow repository's
  default branch. `description` (optional): one line for the pages that show it.
- `branches` (optional): the branches the run pushes in the fleet's repositories, so the
  CI runs it causes there count in its usage (the nightly's `pubrules-nightly`).

`--check` fails on a file that breaks any of that; with `--owner`, on a workflow of
another owner (one owner's control plane never starts another's workflows); with
`--workflows DIR`, holding each workflow at DIR/OWNER/REPO/PATH, on a workflow without
`workflow_dispatch` or an input it does not declare. It reads no network: the caller
fetches the workflows.

`--set` changes when an existing run starts, and nothing else, then writes the file
back in its one canonical form (sorted keys, two-space indent): the writer a person
or a scheduler uses, so a change committed to git is a one-line diff, and a file that
would fail `check` is never written. Adding or removing a run stays a person's edit.
`slots` and `due` say when a run falls due, for whoever starts
it and for the rule that notices a time that passed with no run.
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pubcli import BadData, UsageError
import yaml

from .files import read_json
from .notes import problem

VERSION = 1
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PLACES = ("due",)  # where the values of an input that `asks` names may come from
KEYS = {"workflow", "inputs", "asks", "at", "days", "when", "late_after_minutes", "ref", "description", "branches",
        "by_hand"}
TIMED = ("at", "days", "when", "late_after_minutes")  # what says when a run starts by itself
BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
RUN_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
WORKFLOW = re.compile(r"([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)/(\.github/workflows/[A-Za-z0-9._-]+\.ya?ml)")
LATE = (5, 1440)
DAY = 24 * 60


def minutes(at: str) -> int:
    hours, mins = at.split(":")
    return int(hours) * 60 + int(mins)


def _strings(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v for v in value)


def _times(run: dict) -> list[str]:
    found: list[str] = []
    at = run.get("at")
    if "at" not in run:
        return found
    if not _strings(at):
        found.append("at must be a list of times, HH:MM UTC")
        return found
    bad = [t for t in at if not TIME.fullmatch(t)]
    if bad:
        found.append(f"at: {', '.join(bad)} is not HH:MM, 00:00 to 23:59")
    elif len(set(at)) != len(at):
        found.append("at names a time twice")
    days = run.get("days")
    if "days" in run and (not _strings(days) or set(days) - set(DAYS) or len(set(days)) != len(days)):
        found.append(f"days must be a list of {', '.join(DAYS)}, each once")
    return found


def _late(run: dict) -> list[str]:
    late = run.get("late_after_minutes")
    if isinstance(late, bool) or not isinstance(late, int) or not LATE[0] <= late <= LATE[1]:
        return [f"late_after_minutes must be a whole number from {LATE[0]} to {LATE[1]}"]
    at = run.get("at")
    if not _strings(at) or not all(TIME.fullmatch(t) for t in at) or len(set(at)) != len(at):
        return []
    marks = sorted(minutes(t) for t in at)
    gaps = [b - a for a, b in zip(marks, marks[1:])] + [marks[0] + DAY - marks[-1]]
    if late >= min(gaps):
        return [f"late_after_minutes ({late}) must be less than the shortest gap between two times "
                f"({min(gaps)} minutes)"]
    return []


def _by_hand(run: dict) -> list[str]:
    if run["by_hand"] is not True:
        return ["by_hand must be true, or left out"]
    return [f"by_hand means only a person starts it, so it takes no {key}" for key in TIMED if key in run]


def _by_itself(run: dict) -> list[str]:
    found = []
    if "at" not in run and "when" not in run:
        found.append("needs at, when or both, or by_hand: nothing would start it")
    found += _times(run)
    if "days" in run and "at" not in run:
        found.append("days narrows at, which it lacks")
    when = run.get("when")
    if "when" in run and (not isinstance(when, dict) or set(when) != {"changed"} or not _strings(when["changed"])):
        found.append("when must be {\"changed\": [paths in the state repository]}")
    return found + _late(run)


def _asks(run: dict) -> list[str]:
    asks, inputs = run.get("asks", {}), run.get("inputs", {})
    if not isinstance(asks, dict) or not all(isinstance(k, str) and k and v in PLACES for k, v in asks.items()):
        return [f"asks must be an object of inputs, each with where its values come from: {', '.join(PLACES)}"]
    return [f"asks and inputs both name {key}" for key in sorted(asks) if isinstance(inputs, dict) and key in inputs]


def run_problems(run: Any) -> list[str]:
    """What is wrong with one run's entry, each said without its name."""
    if not isinstance(run, dict):
        return ["must be an object"]
    found = [f"unknown key {k}" for k in sorted(set(run) - KEYS)]
    if not isinstance(run.get("workflow"), str) or not WORKFLOW.fullmatch(run["workflow"]):
        found.append("workflow must be OWNER/REPO/.github/workflows/FILE.yml")
    inputs = run.get("inputs", {})
    if not isinstance(inputs, dict) or not all(isinstance(k, str) and k and isinstance(v, str)
                                               for k, v in inputs.items()):
        found.append("inputs must be an object of strings (GitHub hands a dispatch strings only)")
    found += _asks(run)
    found += _by_hand(run) if "by_hand" in run else _by_itself(run)
    branches = run.get("branches")
    if "branches" in run and (not _strings(branches) or not all(BRANCH.fullmatch(b) for b in branches)):
        found.append("branches must be a list of branch names")
    for key in ("ref", "description"):
        if key in run and (not isinstance(run[key], str) or not run[key].strip()):
            found.append(f"{key} must be a string")
    return found


def problems(block: Any) -> list[str]:
    """What is wrong with a fleet-runs file: empty when nothing is."""
    if not isinstance(block, dict):
        return ["the file must be an object"]
    found = [f"unknown key {k}" for k in sorted(set(block) - {"version", "runs"})]
    if block.get("version") != VERSION:
        found.append(f"version must be {VERSION}")
    runs = block.get("runs")
    if not isinstance(runs, dict):
        return [*found, "runs must be an object of runs by name"]
    for name, run in runs.items():
        if not RUN_NAME.fullmatch(name):
            found.append(f"run {name}: the name must be lower case letters, digits and -, up to 40")
        found += [f"run {name}: {p}" for p in run_problems(run)]
    return found


def owner_problems(block: dict, owner: str) -> list[str]:
    return [f"run {name}: {run['workflow']} is not {owner}'s: a control plane starts only its own owner's workflows"
            for name, run in block["runs"].items() if run["workflow"].split("/")[0].lower() != owner.lower()]


def declared(path: Path) -> dict[str, bool] | None:
    """The inputs a workflow's workflow_dispatch declares, each with whether GitHub refuses a
    dispatch without it (required, and no default); None when it has no workflow_dispatch."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    # YAML 1.1 reads a bare `on` key as True.
    on = data.get("on", data.get(True)) if isinstance(data, dict) else None
    if isinstance(on, str):
        on = {on: None}
    elif isinstance(on, list):
        on = dict.fromkeys(on)
    if not isinstance(on, dict) or "workflow_dispatch" not in on:
        return None
    dispatch = on["workflow_dispatch"] or {}
    inputs = (dispatch.get("inputs") or {}) if isinstance(dispatch, dict) else {}
    return {name: isinstance(given, dict) and given.get("required") is True and given.get("default") is None
            for name, given in inputs.items()}


def input_problems(block: dict, workflows: Path) -> list[str]:
    found = []
    for name, run in block["runs"].items():
        path = workflows / run["workflow"]
        if not path.is_file():
            found.append(f"run {name}: {run['workflow']} is not in the --workflows directory")
            continue
        try:
            inputs = declared(path)
        except (OSError, yaml.YAMLError) as e:
            found.append(f"run {name}: {run['workflow']} can't be read as YAML: {e}")
            continue
        if inputs is None:
            found.append(f"run {name}: {run['workflow']} has no workflow_dispatch, so it can't be started")
            continue
        found += [f"run {name}: {run['workflow']} declares no input {key}"
                  for key in sorted({*run.get("inputs", {}), *run.get("asks", {})} - inputs.keys())]
        # What `asks` names may be left out too: by a run that starts by itself, or by the person.
        found += [f"run {name}: {run['workflow']} requires the input {key} and gives it no default, so GitHub refuses "
                  "to start it without: give it a default there, or a value under inputs"
                  for key, needed in inputs.items() if needed and key not in run.get("inputs", {})]
    return found


def load(path: Path) -> dict:
    block = read_json(path)
    if found := problems(block):
        raise BadData(f"{path}: {'; '.join(found)}")
    return block


def check(path: Path, owner: str | None, workflows: Path | None) -> int:
    block = read_json(path)
    found = problems(block) or ((owner_problems(block, owner) if owner else [])
                                + (input_problems(block, workflows) if workflows else []))
    for p in found:
        problem(f"{path}: {p}")
    if found:
        return 1
    names = ", ".join(sorted(block["runs"])) or "none"
    print(f"{path.name}: {len(block['runs'])} runs ({names})")
    return 0


def slots(run: dict, start: datetime.datetime, end: datetime.datetime) -> Iterator[datetime.datetime]:
    """Each time `run` falls due in [start, end), in order: aware UTC datetimes."""
    if "at" not in run:
        return
    days = set(run.get("days", DAYS))
    marks = sorted(minutes(t) for t in run["at"])
    day = start.astimezone(datetime.UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        if DAYS[day.weekday()] in days:
            for mark in marks:
                at = day + datetime.timedelta(minutes=mark)
                if start <= at < end:
                    yield at
        day += datetime.timedelta(days=1)


def due(run: dict, now: datetime.datetime) -> datetime.datetime | None:
    """The time `run` is due for at `now`: the latest one at or before now whose
    late_after_minutes has not passed; None when no time is open, or it has no times."""
    if "at" not in run:
        return None
    late = datetime.timedelta(minutes=run["late_after_minutes"])
    open_ = list(slots(run, now - late + datetime.timedelta(microseconds=1), now + datetime.timedelta(microseconds=1)))
    return open_[-1] if open_ else None


def dump(block: dict) -> str:
    """The file's one canonical form."""
    return json.dumps(block, indent=2, sort_keys=True) + "\n"


def change(path: Path, name: str, at: list[str] | None, days: list[str] | None, late: int | None,
           *, look: bool = False) -> int:
    """Set the times, days or lateness of the run `name`, refusing a result `check` would. With `look`,
    write nothing, and end with 1 when the file would change."""
    block = load(path)
    if name not in block["runs"]:
        raise UsageError(f"{path.name} has no run {name}; adding a run is a person's edit")
    run = block["runs"][name]
    if at is not None:
        run["at"] = at
    if days is not None:
        if days == ["every"]:
            run.pop("days", None)
        else:
            run["days"] = days
    if late is not None:
        run["late_after_minutes"] = late
    found = problems(block)
    if found:
        raise UsageError(f"not written, {path.name} would be refused: {'; '.join(found)}")
    changes = dump(block) != path.read_text(encoding="utf-8")
    if not look:
        path.write_text(dump(block), encoding="utf-8")
    print(f"{path.name}: run {name} at {', '.join(run.get('at', [])) or 'no time'}"
          f"{' on ' + ', '.join(run['days']) if 'days' in run else ''}, late after {run['late_after_minutes']} minutes")
    return 1 if look and changes else 0
