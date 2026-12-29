"""The repos connector: a repos file, which says which repositories the board grades."""

from __future__ import annotations

import json
from pathlib import Path

from pubrules.api import repo_entries

from .base import Connector, Fact


class Repos(Connector):
    name = "repos"

    def listed(self, path: Path) -> Fact:
        """A repos file's entries: each repository, its roles and, where the file's `profiles`
        names one, the profile the board grades it by."""
        response, call = self.get("listed", f"file:{path}", f"file:{path.name}")
        if not response.ok:
            return Fact(None, (call,), response.message())
        try:
            entries = repo_entries(response.body or b"", path.name)
            profiles = json.loads(response.body or b"").get("profiles", {})
            if not isinstance(profiles, dict) or not all(isinstance(p, str) for p in profiles.values()):
                raise ValueError(f"{path.name}'s \"profiles\" must be an object, from OWNER/NAME to a profile's name")
            return Fact([{**e, "profile": profiles[e["repo"]]} if e["repo"] in profiles else e
                         for e in entries], (call,))
        except ValueError as e:
            return Fact(None, (call,), str(e))
