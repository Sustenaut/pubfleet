"""Steps reading `pubfleet --describe`, and the pubfleet calls in the workflows and scripts."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from integrations.calls import Unavailable
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet import cli, discover, nightly_causes, notes, variables

scenarios("command_line.feature")

ROOT = Path(__file__).resolve().parents[2]
# A call, up to what ends it: a pipe, a redirection, a list operator or a closing parenthesis.
CALL = re.compile(r"(?:^|[\s(!])(?:pubfleet|python -I -m pubfleet\.cli) (?P<said>[a-z-][^|>;&)]*)")
OPTION = re.compile(r"(?<![\w-])--[a-z][a-z-]*")


def commands(result):
    """Each command of --describe, by the words that name it."""
    found = {}

    def walk(those):
        for one in those:
            walk(one["commands"]) if one["commands"] else found.update({one["path"]: one})
    walk(json.loads(result.stdout)["commands"])
    return found


def calls(*files):
    """Each call in the files' code: where it is and what follows `pubfleet`, continued lines joined."""
    for path in files:
        text = re.sub(r"\\\n\s*", "", path.read_text(encoding="utf-8"))
        args = " ".join(line for line in text.splitlines() if re.search(r"\bargs\+?=\(", line))
        for line in text.splitlines():
            if line.lstrip().startswith(("#", "- name:", "description:", "echo ")):
                continue
            for call in CALL.finditer(line.replace("${{", "")):
                said = call["said"]
                yield f"{path.name}: pubfleet {said}", said + (f" {args}" if "args[@]" in said else "")


def shipped(*directories):
    return [p for d in directories for p in sorted((ROOT / d).iterdir()) if p.suffix in (".yml", ".sh")]


def named(said, known):
    return max((path for path in known if f"{said} ".startswith(f"{path} ")), key=len, default=None)


@then("the commands for a person and an LLM are:")
def offered(result, datatable):
    have = [[path, one["writes"] or "no"] for path, one in sorted(commands(result).items()) if one["for"] == ["person", "llm"]]
    assert have == datatable[1:], have


@then("every other command is for a machine only")
def machines(result):
    assert {tuple(one["for"]) for one in commands(result).values()} == {("person", "llm"), ("machine",)}


@then("the help lists none of those")
def unlisted(result):
    said = subprocess.run([str(Path(sys.executable).parent / "pubfleet"), "--help"], capture_output=True, text=True, check=True).stdout
    listed = {line.split()[0] for line in said.partition("commands:")[2].splitlines() if re.match(r"    \S", line)}
    assert listed == {path.split()[0] for path, one in commands(result).items() if one["for"] != ["machine"]}


@then(parsers.parse('each call in "{one}" and "{other}" names a command, its options and all it requires'))
def known_calls(result, one, other):
    known = commands(result)
    common = {f for o in json.loads(result.stdout)["options"] for f in o["flags"]}
    wrong, seen = [], 0
    for where, said in calls(*shipped(one, other)):
        seen += 1
        given = set(OPTION.findall(said))
        if said.startswith("--version"):
            continue
        if (path := named(said, known)) is None:
            wrong.append(f"{where}: no such command")
            continue
        options = known[path]["options"]
        if more := given - common - {f for o in options for f in o["flags"]}:
            wrong.append(f"{where}: no option {', '.join(sorted(more))}")
        wrong += [f"{where}: needs {o['flags'][-1]}" for o in options if o["required"] and not given & set(o["flags"])]
    assert seen >= 12, seen
    assert not wrong, "\n".join(wrong)


@then("each of them that changes something on GitHub or in storage says --yes")
def agreed(result):
    known = commands(result)
    silent = [where for where, said in calls(*shipped(".github/workflows", ".github/nightly"))
              if (path := named(said, known)) and known[path]["writes"] in ("remote", "severe") and "--yes" not in said]
    assert not silent, silent


@then(parsers.parse('nightly.yml and the workflows it calls themselves call only "{paths}"'))
def outside_scripts(result, paths):
    known = commands(result)
    files = sorted((ROOT / ".github/workflows").glob("nightly*.yml"))
    assert len(files) == 4, files
    assert {named(said, known) for file in files for _, said in calls(file)} == set(paths.split(", "))


@then(parsers.parse('stdout is the one line "{text}"'))
def one_line(result, text):
    assert result.stdout == text + "\n", result.stdout


# --- In this process, where what GitHub holds is said here ------------------------------


@pytest.fixture
def asked():
    return []


@given(parsers.re("GitHub's variables (?P<state>differ from|are) what the state says"))
def variables_are(monkeypatch, asked, state):
    monkeypatch.setattr(variables, "run", lambda path, names, apply, repos_file: asked.append(apply) or (state != "are", False))


def _main(capsys, *arguments):
    capsys.readouterr()
    return cli.main(list(arguments)), capsys.readouterr()


@when(parsers.re('variables set is run with "(?P<options>[^"]*)"'), target_fixture="ended")
def set_variables(pubtest_ctx, monkeypatch, capsys, options):
    monkeypatch.chdir(pubtest_ctx.directory)
    return _main(capsys, "variables", "set", *options.split())


@then(parsers.re("it ends with (?P<code>\\d+), having (?P<done>set|shown) them"))
def having(ended, asked, code, done):
    assert (ended[0], asked) == (int(code), [done == "set"]), ended


@given(parsers.parse('the owner "{owner}" has "{one}" and "{other}"'))
def owned(monkeypatch, one, other):
    monkeypatch.setattr(discover, "listing", lambda owner, api: [{"name": n, "archived": False, "private": False} for n in (one, other)])
    monkeypatch.setattr(discover, "entry", lambda owner, name, api: {"board": True, "protect": False, "govern": False})


@when(parsers.parse('state discover is run with "{options}"'), target_fixture="ended")
def discovered(pubtest_ctx, monkeypatch, capsys, options):
    monkeypatch.chdir(pubtest_ctx.directory)
    pubtest_ctx.before = Path("state.json").read_bytes()
    return _main(capsys, "state", "discover", *options.split())


@then(parsers.parse('it ends with {code:d}, having printed "{text}"'))
def printed(ended, code, text):
    assert (ended[0], ended[1].out) == (code, f"{text}\n"), ended


@then('the file "state.json" is as it was')
def untouched(pubtest_ctx):
    assert (pubtest_ctx.directory / "state.json").read_bytes() == pubtest_ctx.before


@when(parsers.parse('pubfleet notes "{one}" and "{other}"'), target_fixture="texts")
def noting(one, other):
    return [one, other]


@then("each stands at the start of its line")
def at_the_start(texts, capsys, monkeypatch):
    monkeypatch.setattr(notes, "quiet", False)
    for text in texts:
        notes.note(text)
    assert capsys.readouterr().err.splitlines() == texts


@then("with -q neither is said, and a problem still is")
def hushed(texts, capsys, monkeypatch):
    monkeypatch.setattr(notes, "quiet", True)
    for text in texts:
        notes.note(text)
    notes.problem("three")
    assert capsys.readouterr().err == "pubfleet: three\n"


@given('the integration behind "nightly-causes" can\'t be reached')
def unreachable(monkeypatch):
    def run(*_):
        raise Unavailable("github", "GET", "no answer")
    monkeypatch.setattr(nightly_causes, "run", run)


@when("nightly-causes is run", target_fixture="ended")
def causes(capsys):
    return _main(capsys, "nightly-causes", "--repo", "o/one")


@then(parsers.parse("it ends with {code:d}, and doesn't ask for a report"))
def no_report(ended, code):
    assert ended[0] == code and "this is a bug" not in ended[1].err, ended
