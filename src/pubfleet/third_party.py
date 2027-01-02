"""`pubfleet third-party`: what the third-party versions a pull request brings can do
that the ones it replaces could not. It is a report for a person and blocks nothing.

    pubfleet third-party locks BASE HEAD --output moved.json
    pubfleet third-party read moved.json --output DIR [--minutes M]

Two commands for two jobs (third-party.yml), so that a downloaded archive is never
opened where a token or a private repository is:

- `--locks` compares the lock files of two checkouts, the pull request's and its
  base's: Python locks with hashes (pip's and uv's), package-lock.json and
  Cargo.lock, wherever they are. It writes each version the base has nowhere,
  with the hashes the locks give and the version it replaces: the highest of the
  base's below it, or the lowest there is. It opens nothing but locks. Our own
  packages (OWN) are left out. What it can't tell is a note: a lock it can't read,
  a package from another address than its registry's, a hash that a version we
  have didn't have.
- `--read` takes that file and no checkout. It fetches each new version and the
  one it replaces from its registry (integrations' `release` and `archive`, which
  returns only what has a hash the lock gives). A process of its own finds where the two come from
  (third_party_source.py, `pubdep source`), and another reads them (third_party_one.py, `pubdep
  external`), which asks nobody anything. It writes DIR/summary.md and
  DIR/report.json, and prints counts only: a name in an archive is its author's,
  and a log line can be a command to GitHub.

A version that could not be fetched, does not match its hash, is refused by the
reader or ran out of time is "not read", with why: never left out, and never a
failure. What is not reached within M minutes is not read either, so the report is
always written. When only its source could not be looked for, the rest is said
without it, with why.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from integrations.calls import Caller, IntegrationError
from integrations.clients.registries import File, Registries
from pubrules.api import version_key

FORMAT = 1
# Our own packages: pubrules' list, which test_third_party.py holds this one to.
OWN = {"pypi": frozenset({"pubrules", "pubdeploy", "pubsec", "pubfleet", "pubhost", "pubtestrules", "pubdocrules",
                          "pubint", "pubbase", "pubdep", "pubcli"})}
REGISTRY = {"npm": "https://registry.npmjs.org/", "crates": "registry+https://github.com/rust-lang/crates.io-index",
            "pypi": "https://pypi.org/simple"}
# Where our own packages come from when it isn't a registry. By address, not by name: one
# of our names from elsewhere is worth a note. An address with /../ in it leads elsewhere.
OURS = re.compile(r"(?:git\+)?(?:https|ssh)://(?:git@)?github\.com/Sustenaut/(?!(?:.*/)?\.\.?(?:/|$))", re.I)
UNREAD_LOCKS = {"pnpm-lock.yaml", "yarn.lock", "bun.lock", "Pipfile.lock"}
MOST_BYTES = 150_000_000  # one archive; the largest compiled wheels are not worth a job's memory
READER = Path(__file__).with_name("third_party_one.py")
SOURCE = Path(__file__).with_name("third_party_source.py")
SECONDS = 120  # for reading one pair of archives
LOOKING = 90  # seconds for finding where a pair comes from, all in the first half of the minutes given
WORKERS = 4
SHOWN = 100  # versions in a part of the summary; report.json has all
ROOM = 200_000  # bytes for each of its four parts: GitHub takes 1 MiB in all, or none of it
LINES, WIDTH = 40, 400  # of one version's report in the summary
_PINNED = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*={2,3}\s*([^\s;\\]+)(.*?)(?=(?:^\S)|\Z)", re.M | re.S)
# A pip requirement from an address, and an option that names another place to take packages from.
_ADDRESSED = re.compile(r"^(?![\s#]).*?://\S*", re.M)
NOT_COVERED = "Not covered: GitHub Actions, container images, and a release's other wheels, such as those for another system or Python."

Versions = dict[tuple[str, str], dict[str, set[str]]]  # (ecosystem, package): version: the hashes its locks give


# The locks


def _name(ecosystem: str, name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower() if ecosystem == "pypi" else name


def _from(notes: list[str], name: str, address: str, registry: str) -> None:
    # As written, for its host; and decoded, since pip reads %2e%2e as ..
    if not (OURS.match(address) and OURS.match(unquote(address))):
        notes.append(f"{name} comes from {address}, not from {registry}")


def _pip(text: str, notes: list[str]) -> Iterator[tuple[str, str, str, set[str]]]:
    """A lock with hashes, or the exact versions of a requirements file without."""
    for name, version, rest in _PINNED.findall(text):
        yield "pypi", name, version, set(re.findall(r"--hash=(sha\d+:[0-9a-f]+)", rest))
    for line in _ADDRESSED.findall(text):
        name, _, address = line.rpartition(" @ ") if " @ " in line else line.rpartition(" ")
        if address.rstrip("/") != REGISTRY["pypi"]:
            _from(notes, name.strip() or "a package", address, "PyPI")


def _packages(text: str, notes: list[str]) -> Iterator[tuple[str, str, str, set[str]]]:
    """A lock with [[package]] tables: cargo's, uv's or poetry's."""
    for one in tomllib.loads(text).get("package", []):
        source, name, version = one.get("source"), one["name"], one.get("version")
        if isinstance(source, str):
            if source == REGISTRY["crates"]:
                yield "crates", name, version, {f"sha256:{one['checksum']}"} if "checksum" in one else set()
            else:
                _from(notes, name, source, "crates.io")
            continue
        address = next((source[key] for key in ("git", "url", "registry") if key in source), None) if source else None
        if address and address.rstrip("/") != REGISTRY["pypi"]:
            _from(notes, name, address, "PyPI")
        elif address or "files" in one:  # poetry names no source for PyPI's
            files = [*one.get("wheels", []), *one.get("files", []), *([one["sdist"]] if one.get("sdist") else [])]
            yield "pypi", name, version, {file["hash"] for file in files if "hash" in file}


def _npm(said: dict[str, Any], notes: list[str]) -> Iterator[tuple[str, str, str, set[str]]]:
    for where, one in said["packages"].items():
        if "node_modules/" not in where or one.get("link") or "version" not in one or one.get("inBundle"):
            continue
        name, resolved = one.get("name") or where.rsplit("node_modules/", 1)[1], str(one.get("resolved", ""))
        if resolved and not resolved.startswith(REGISTRY["npm"]):
            _from(notes, name, resolved, "npm")
            continue
        yield "npm", name, one["version"], set(str(one.get("integrity", "")).split())


def locked(root: Path) -> tuple[Versions, list[str]]:
    """Each third-party version a checkout locks, and what could not be told."""
    found: Versions = {}
    notes: list[str] = []
    for here, folders, files in os.walk(root):
        folders[:] = sorted(one for one in folders if one != "node_modules" and not one.startswith("."))
        for file in sorted(files):
            path = Path(here) / file
            if path.is_symlink() or not (file.endswith((".lock", "-lock.json", "-lock.yaml", "npm-shrinkwrap.json"))
                                         or (file.endswith(".txt") and re.search(r"(?:^|[-.])requirements", file))):
                continue
            where = path.relative_to(root).as_posix()
            if file in UNREAD_LOCKS:
                notes.append(f"{where} is a kind of lock this report can't read")
                continue
            try:
                text = path.read_text(encoding="utf-8")
                if file in ("package-lock.json", "npm-shrinkwrap.json"):
                    said = json.loads(text)
                    if "packages" not in said:
                        notes.append(f"{where} has npm's old format, which this report can't read")
                        continue
                    ones = list(_npm(said, notes))
                elif re.search(r"^\[\[package\]\]", text, re.M):
                    ones = list(_packages(text, notes))
                else:
                    ones = list(_pip(text, notes))
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as failed:
                notes.append(f"{where} can't be read: {type(failed).__name__}")
                continue
            for ecosystem, name, version, hashes in ones:
                name = _name(ecosystem, name)
                try:
                    version_key(str(version))
                except ValueError:
                    notes.append(f"{name} {version} in {where} is no version this report can order")
                    continue
                if name not in OWN.get(ecosystem, ()):
                    found.setdefault((ecosystem, name), {}).setdefault(str(version), set()).update(hashes)
    return found, notes


def moved(base: Path, head: Path) -> dict[str, Any]:
    """What `head` locks and `base` doesn't."""
    (old, had_notes), (new, notes) = locked(base), locked(head)
    ones = []
    for (ecosystem, name), versions in sorted(new.items()):
        had = old.get((ecosystem, name), {})
        for version, hashes in sorted(versions.items(), key=lambda one: version_key(one[0])):
            if version in had:
                if had[version] and hashes - had[version]:
                    notes.append(f"{name} {version} is not new, and has a hash it didn't have: {' '.join(sorted(hashes - had[version]))}")
                continue
            below = [one for one in had if version_key(one) < version_key(version)]
            have = max(below, key=version_key) if below else min(had, key=version_key, default=None)
            ones.append({"ecosystem": ecosystem, "name": name, "version": version, "hashes": sorted(hashes),
                         "have": {"version": have, "hashes": sorted(had[have])} if have else None})
    return {"format": FORMAT, "moved": ones, "notes": [one for one in dict.fromkeys(notes) if one not in had_notes]}


# The archives


class NotRead(Exception):
    """Why a version has no report."""


def pick(ecosystem: str, files: tuple[File, ...], hashes: set[str]) -> File:
    """The file of a release that is installed on Linux, among those its lock has a hash of."""
    if not hashes:
        raise NotRead("its lock gives no hash")
    known = [file for file in files if file.hashes & hashes] if ecosystem == "pypi" else list(files)
    ranked = sorted((rank, file.name, file) for file in known for rank in [_rank(file.name)] if rank is not None)
    if not ranked:
        raise NotRead("its registry has no file for Linux with a hash the lock knows")
    return ranked[0][2]


def _rank(name: str) -> tuple[int, int] | None:
    """How well a file suits Linux and a new Python, the best the lowest, as pip has it: a
    wheel for this system before one for any, and a source archive last. None for one that doesn't."""
    if not name.endswith(".whl"):
        return (0, 0) if name.endswith((".tgz", ".crate")) else (2, 0)
    if name.endswith("-none-any.whl"):
        return (1, 0)
    python = re.search(r"-cp3(\d+)-(?:cp3\d+|abi3)-", name)
    return (0, -int(python[1]) if python else 0) if "manylinux" in name and "x86_64" in name else None


def _fetched(registries: Any, one: dict[str, Any], version: str, hashes: set[str], folder: Path) -> tuple[Path, str, dict]:
    """Where one archive was put, its sha256, and its registry's record of the release."""
    ecosystem, name = one["ecosystem"], one["name"]
    try:
        release = registries.release(ecosystem, name, version)
        if release is None:
            raise NotRead(f"its registry has no {version}")
        file = pick(ecosystem, release.files, hashes)
        if (file.size or 0) > MOST_BYTES:
            raise NotRead(f"{file.name} is larger than {MOST_BYTES // 1_000_000} MB")
        data = registries.archive(ecosystem, file.url, hashes, MOST_BYTES)
    except (IntegrationError, ValueError) as failed:
        raise NotRead(f"{version} could not be fetched: {failed}") from failed
    ends = (".whl", ".zip", ".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".crate")
    path = folder / f"archive{next((end for end in ends if file.name.endswith(end)), '')}"
    folder.mkdir()
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest(), release.record


def _process(script: Path, given: dict[str, Any], seconds: float, scratch: str) -> Any:
    """What a script says of what it is given, in a process with nothing in its environment.
    Out of time, all it started is stopped with it."""
    with subprocess.Popen([sys.executable, "-I", str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, cwd=scratch, start_new_session=True,
                          env={"PATH": os.defpath, "TMPDIR": scratch}) as running:
        try:
            said, _ = running.communicate(json.dumps(given).encode(), timeout=max(seconds, 0.1))
        except subprocess.TimeoutExpired as late:
            os.killpg(running.pid, signal.SIGKILL)
            raise NotRead(f"it took longer than {round(seconds)} seconds") from late
    try:
        return json.loads(said)
    except ValueError as none:
        raise NotRead(f"it stopped with exit {running.returncode}") from none


def one_read(registries: Any, one: dict[str, Any], half: float, deadline: float, source: Path = SOURCE) -> dict[str, Any]:
    """One new version's report: where it comes from by one process, and what it can do by
    another. The second matters more, so after `half` the first is left out."""
    with tempfile.TemporaryDirectory() as scratch:
        new, digest, record = _fetched(registries, one, one["version"], set(one["hashes"]), Path(scratch) / "new")
        given = {"new": str(new), "record": record if one["ecosystem"] == "npm" else None, "digests": [digest, None]}
        if one["have"]:
            have, digest, _ = _fetched(registries, one, one["have"]["version"], set(one["have"]["hashes"]), Path(scratch) / "have")
            given["have"], given["digests"][1] = str(have), digest
        unsourced = ""
        try:
            left = min(LOOKING, half - time.monotonic())
            if left <= 0:
                raise NotRead("no time was left to look")
            found = _process(source, given, left, scratch)
            given["source"], unsourced = found.get("source"), found.get("refused", "")
        except NotRead as why:
            unsourced = str(why)
        try:
            said = _process(READER, given, min(SECONDS, deadline - time.monotonic()), scratch)
        except NotRead as why:
            raise NotRead(f"reading it failed: {why}") from why
    if "refused" in said:
        raise NotRead(said["refused"])
    unsourced = said.pop("unsourced", "") or unsourced
    return said | ({"unsourced": unsourced} if unsourced else {})


def read(given: dict[str, Any], minutes: float, registries: Any = None, source: Path = SOURCE) -> dict[str, Any]:
    """Every new version's report, or why it has none, within the time given."""
    began = time.monotonic()
    half, deadline = began + minutes * 30, began + minutes * 60
    registries = registries or Registries(Caller("pubfleet"))
    waiting: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
    done: queue.SimpleQueue[tuple[str, dict[str, Any]]] = queue.SimpleQueue()

    def work() -> None:
        while time.monotonic() < deadline:
            try:
                one = waiting.get_nowait()
            except queue.Empty:
                return
            try:
                done.put((_key(one), one_read(registries, one, half, deadline, source)))
            except NotRead as why:
                done.put((_key(one), {"not_read": str(why)}))
            except Exception as failed:  # noqa: BLE001 - one version's failure is not the report's
                done.put((_key(one), {"not_read": f"it failed: {type(failed).__name__}"}))

    for one in given["moved"]:
        waiting.put(one)
    for _ in range(WORKERS):  # daemons: one still fetching at the end holds up no report
        threading.Thread(target=work, daemon=True).start()
    found: dict[str, dict[str, Any]] = {}
    while len(found) < len(given["moved"]) and (left := deadline - time.monotonic()) > 0:
        try:
            key, said = done.get(timeout=left)
        except queue.Empty:
            break
        found[key] = said
    return {"format": FORMAT, "notes": given["notes"],
            "versions": [one | found.get(_key(one), {"not_read": "the time was over before it was read"}) for one in given["moved"]]}


def _key(one: dict[str, Any]) -> str:
    return f"{one['ecosystem']} {one['name']} {one['version']}"


# The report


def to_look_at(one: dict[str, Any]) -> bool:
    return bool(one.get("report", {}).get("loud") or one.get("record"))


def _plain(text: str) -> str:
    """One line of text for HTML: nothing in it is markup, or anything a terminal would obey."""
    said = "".join(sign if sign.isprintable() else json.dumps(sign)[1:-1] for sign in text)
    return html.escape(said if len(said) <= WIDTH else f"{said[:WIDTH]}…")


def _shown(one: dict[str, Any]) -> str:
    unsourced = [f"  source: could not be looked for: {one['unsourced']}"] if one.get("unsourced") else []
    lines = [*one["text"].split("\n"), *unsourced, *(f"  npm's record differs: {line}" for line in one["record"])]
    more = [f"  and {len(lines) - LINES} more lines, in report.json"] if len(lines) > LINES else []
    return "\n".join(_plain(line) for line in lines[:LINES] + more)


def _block(shown: list[str], what: str) -> str:
    """As many as there is room for, and how many more there are."""
    kept, room = 0, ROOM
    for one in shown[:SHOWN]:
        room -= len(one.encode()) + 1
        if room < 0:
            break
        kept += 1
    more = f"\nAnd {len(shown) - kept} more {what}, in report.json.\n" if len(shown) > kept else ""
    return "<pre>\n" + "\n".join(shown[:kept]) + f"\n</pre>\n{more}"


def counts(report: dict[str, Any]) -> tuple[int, int, int]:
    """How many new versions there are, how many to look at, and how many were not read."""
    ones = report["versions"]
    return len(ones), sum(map(to_look_at, ones)), sum("not_read" in one for one in ones)


def summary(report: dict[str, Any]) -> str:
    total, look, unread = counts(report)
    out = ["# Third-party updates\n", f"{total} new, {look} to look at, {unread} not read. This report blocks nothing, and "
           f"nothing in it says that a version is safe. {NOT_COVERED}\n"]
    unreadable = [_plain(f"{_key(one)}: {one['not_read']}") for one in report["versions"] if "not_read" in one]
    looked = [one for one in report["versions"] if "not_read" not in one]
    loud, quiet = ([_shown(one) for one in looked if to_look_at(one) == look_] for look_ in (True, False))
    if loud:
        out += ["## To look at\n", _block(loud, "to look at")]
    if unreadable:
        out += ["## Not read\n", _block(unreadable, "not read")]
    if report["notes"]:
        out += ["## Not told from the locks\n", _block([_plain(one) for one in report["notes"]], "notes")]
    if quiet:
        out += [f"<details><summary>{len(quiet)} with nothing new that this report can see</summary>\n", _block(quiet, "versions"), "</details>\n"]
    return "\n".join(out)


def write_locks(base: Path, head: Path, out: Path) -> int:
    found = moved(base, head)
    out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    print(f"{len(found['moved'])} new third-party versions")
    return 0


def write_report(given: Path, out: Path, minutes: float, registries: Any = None, source: Path = SOURCE) -> int:
    said = json.loads(given.read_text(encoding="utf-8"))
    report = read(said, minutes, registries, source)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    (out / "summary.md").write_text(summary(report), encoding="utf-8")
    total, look, unread = counts(report)
    print(f"{total} new third-party versions, {look} to look at, {unread} not read")
    if look or unread or report["notes"]:
        print(f"::warning title=Third-party updates::{look} of {total} new versions can do something they could not, or brought "
              f"something that runs by itself; {unread} could not be read, and {len(report['notes'])} notes. This run's summary names them.")
    return 0
