"""git in the working tree, for what pubfleet reads of it: on integrations' Caller, as
every other program and service it asks (local.tools)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def git(root: Path, *args: str, missing: tuple[int, ...] = ()) -> Any:
    """One git command in `root`: its ProgramResult. Raises RuntimeError when it exits with one of no meaning (above 1)."""
    from integrations.calls import Caller  # noqa: PLC0415
    said = Caller("pubfleet").run("local.tools", "git-local", ["git", *args], cwd=root)
    if said.exit not in (0, 1, *missing):
        raise RuntimeError(f"git {args[0]} failed: {said.error_text().strip()}")
    return said
