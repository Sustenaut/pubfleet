"""What a command says on stderr beside its answer, which goes to stdout.

GitHub reads `::warning::`, and the wave workflows `order: ` and `pubfleet: `, at the start of a
line only, so a note is written as it is, with nothing in front. Secrets are taken out, as
pubcli does for everything it writes there."""

from __future__ import annotations

import sys

from pubcli import redact

quiet = False  # -q: cli.py sets it for the command it runs


def note(text: str) -> None:
    """Something to know, which `-q` leaves out."""
    if not quiet:
        print(redact(text), file=sys.stderr)


def problem(text: str) -> None:
    """Something wrong, said before the command fails: `-q` keeps it."""
    print(redact(f"pubfleet: {text}"), file=sys.stderr)
