"""Reads one new release beside the one it replaces, in a process of its own:
`python -I third_party_one.py`, for third_party.py. It imports nothing of pubfleet's.

Standard input is JSON: `new` and maybe `have`, the paths of two archives, and for an
npm package `record`, what npm's registry says of the new one. Standard output is
JSON: pubdep's report as data and as text, and how the record differs from the
package's own package.json; or `refused`, with why. npm installs what the record
says, dependencies and install scripts, so a package.json that says something else is
how a package can look harmless.
"""

from __future__ import annotations

import json
import resource
import sys
from pathlib import Path
from typing import Any

from pubdep import external, release

MEMORY = 2_000_000_000  # bytes, and four run at once; an archive that takes more is not read
HOOKS = ("preinstall", "install", "postinstall")


def differs(new: Any, record: dict[str, Any]) -> list[str]:
    """How npm's record of a release differs from what its package.json says."""
    listed = {**(record.get("optionalDependencies") or {}), **(record.get("dependencies") or {})}
    found = [f"it needs {name} {listed[name]}, and package.json doesn't say so" for name in sorted(listed.keys() - new.needs.keys())]
    found += [f"package.json needs {name} {new.needs[name]}, and the record doesn't say so"
              for name in sorted(new.needs.keys() - listed.keys())]
    found += [f"it needs {name} {listed[name]}, and package.json {new.needs[name]}"
              for name in sorted(listed.keys() & new.needs.keys()) if str(listed[name]) != new.needs[name]]
    scripts = record.get("scripts") or {}
    for hook in HOOKS:
        said, own = str(scripts.get(hook, "")), new.runs.get(hook, ("", ""))[0]
        if said and not own:
            found.append(f"it runs {hook}: {said}, and package.json has none")
        elif own and not said and not record.get("hasInstallScript"):
            found.append(f"package.json runs {hook}: {own}, and the record doesn't say so")
        elif said and own != said and not own.startswith(f"{said}; "):
            found.append(f"it runs {hook}: {said}, and package.json {own}")
    return found


def main() -> int:
    given = json.load(sys.stdin)
    try:
        had = release.read(Path(given["have"])) if given.get("have") else None
        new = release.read(Path(given["new"]), had)
        report = external.compared(new, had)
    except (release.Refused, ValueError, MemoryError) as refused:
        print(json.dumps({"refused": str(refused) or type(refused).__name__}))
        return 0
    print(json.dumps({"report": external.as_json(report), "text": external.as_text(report),
                      "record": differs(new, given["record"]) if given.get("record") else []}))
    return 0


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    sys.exit(main())
