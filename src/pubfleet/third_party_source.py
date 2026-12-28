"""Finds where one new release and the one it replaces come from, in a process of its own:
`python -I third_party_source.py`, for third_party.py. It imports nothing of pubfleet's.

Standard input is JSON: `new` and maybe `have`, the paths of two archives. Standard
output is JSON: `source`, what `pubdep source` finds of them (rebuilt by OSS Rebuild, in
the project's public repository, or unexplained), or `refused`, with why. This one has a
network and opens archives, so it reads no code in them: it compares bytes.
third_party_one.py reads the code, and asks nobody anything.
"""

from __future__ import annotations

import json
import resource
import sys
import tempfile
from pathlib import Path

from pubdep import archives, source

MEMORY = 2_000_000_000  # bytes, for this and for each git it starts


def main() -> None:
    given = json.load(sys.stdin)
    try:
        with tempfile.TemporaryDirectory() as folder:
            found = source.gather(source.clients(Path(folder)), Path(given["new"]),
                                  Path(given["have"]) if given.get("have") else None)
    except (archives.Refused, ValueError, MemoryError) as refused:
        print(json.dumps({"refused": str(refused) or type(refused).__name__}))
        return
    print(json.dumps({"source": found}))


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    main()
