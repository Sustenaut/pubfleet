"""`pubfleet merges`: does a green pull request in this repository merge by itself?

    pubfleet merges [--queue true|false] [--automerge JSON]

One rule, for the nightly (.github/nightly/lib.sh, `merges_here`) and for whoever else merges
without a person (the convergence engine imports `answer`), so that turning something on or off is
one change of the state file and no change of them. It goes by the repository's own files, here the
directory it runs in, and asks GitHub nothing.

- **held**: a merge there applies Terraform, and the state file's `automerge` block doesn't turn
  that on (`{"terraform": true}`; false when left out). This comes first, whatever else is said.
- **yes**: the state file says `"queue": true` for it, or it releases a package (pubrel's
  release.json) and deploys nothing on merge (no deploy block, not kind service).
- **no**: any other. A person merges there.

A merge applies Terraform where a workflow calls pubhost's reusable terraform.yml. The name of a
workflow says nothing: pubhost has a terraform.yml of its own, which applies nothing there. The
call is looked for as its name on any line that isn't a comment, however the YAML around it is
written: one too many is left to a person, one missed would be applied without one.

It exits 0 for yes. For the others it prints the reason and exits 1.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

from pubcli import UsageError

from .files import read_json

BLOCK = "automerge"
TERRAFORM = "terraform"
# The name on any line that isn't a comment: YAML lets `uses:` be written in many ways.
APPLIES = re.compile(r"^[^#\n]*/pubhost/\.github/workflows/terraform\.yml@", re.M | re.I)
WORKFLOWS = ".github/workflows"


class Answer(NamedTuple):
    answer: str  # yes, no or held
    since: str  # what decided it: setting, package, terraform, no-package or deploys
    words: str = ""  # why a person merges, for people; nothing for yes


def problems(state: dict[str, Any]) -> list[str]:
    """What is wrong with the state's automerge block, one phrase each; nothing without one."""
    block = state.get(BLOCK, {})
    if not isinstance(block, dict):
        return [f"its {BLOCK} block must be an object"]
    out = [f"its {BLOCK} block: {key} is not a setting; it takes {TERRAFORM}" for key in sorted(block.keys() - {TERRAFORM})]
    if not isinstance(block.get(TERRAFORM, False), bool):
        out.append(f"its {BLOCK} block: {TERRAFORM} must be true or false")
    return out


def answer(*, queue: bool, automerge: dict[str, Any], config: Any, releases: bool, workflows: Iterable[str]) -> Answer:
    """Whether a green pull request merges by itself in a repository: `queue` is its own setting and
    `automerge` the state's block; `config` is its pubrules.json (None without one), `releases`
    whether it has a release.json, and `workflows` the texts of its workflows."""
    if automerge.get(TERRAFORM) is not True and any(APPLIES.search(text) for text in workflows):
        return Answer("held", "terraform", "merging here applies Terraform, which is left to a person for now")
    if queue:
        return Answer("yes", "setting")
    if not releases:
        return Answer("no", "no-package", "this repository releases no package")
    if isinstance(config, dict) and ("deploy" in config or config.get("kind") == "service"):
        return Answer("no", "deploys", "this repository deploys on merge")
    return Answer("yes", "package")


def run(queue: bool, automerge: str) -> int:
    """`answer` for the directory this runs in."""
    here = Path()
    try:
        block = json.loads(automerge or "{}")
    except ValueError as e:
        raise UsageError(f"--automerge is not JSON: {e}") from None
    if bad := problems({BLOCK: block}):
        raise UsageError("; ".join(bad))
    own = here / "pubrules.json"
    found = answer(queue=queue, automerge=block, releases=(here / "release.json").is_file(),
                   config=read_json(own) if own.is_file() else None,
                   workflows=[p.read_text(encoding="utf-8") for p in sorted((here / WORKFLOWS).glob("*.y*ml"))])
    if found.answer == "yes":
        return 0
    print(found.words)
    return 1
