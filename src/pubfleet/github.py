"""GitHub, as pubfleet reads and sets it: every call through integrations.clients.gh
(`gh api`, `gh variable set`) on one Caller, live, or under pubtest replayed or
recorded. A repository's pubrules.json is read through pubrules.api.remote_config,
except the checked-out repository's own, which `GitHub.with_own` answers from the
copy beside the state file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from integrations.calls import Unavailable
from integrations.clients.gh import GhRefused, gh_api, gh_set
from pubrules.api import github_caller, protection_entry, remote_config

OWN = "pubrules.json"

# What a GitHub call raises: GitHub (or gh) said no, with the HTTP status when gh named
# one; or GitHub could not be asked at all (gh is not installed, or every try timed out).
GITHUB_FAILED = (GhRefused, Unavailable)


def status(error: Exception) -> int | None:
    """The HTTP status of a failed GitHub call; None when gh named none or GitHub was not asked."""
    found = getattr(error, "status", None)
    return found if isinstance(found, int) else None


def said(error: Exception) -> str:
    """What a failed GitHub call says, without the plugin and operation it was."""
    return getattr(error, "detail", None) or str(error)


class GitHub:
    """The GitHub calls of one pubfleet command, on one Caller."""

    def __init__(self, caller: Any = None, own: tuple[str, Path] | None = None):
        self.caller = caller or github_caller("pubfleet")
        self.own = own
        self.configs: dict[str, Any] = {}  # each repository's pubrules.json, read once a command

    def __call__(self, method: str, path: str, body: Any = None) -> Any:
        return gh_api(self.caller, method, path, body)

    def set(self, kind: str, name: str, repo: str, value: str, environment: str | None = None) -> str | None:
        """Set one secret or variable, the value on gh's standard input; what gh said if it refused."""
        return gh_set(self.caller, kind, name, repo, value, environment)

    def with_own(self, slug: str, path: Path) -> GitHub:
        """This, but answering `slug`'s pubrules.json from the file at `path`."""
        return GitHub(self.caller, (slug, path))

    def config(self, slug: str) -> Any:
        """`slug`'s pubrules.json, parsed, or a ValueError saying why not; read from GitHub once a
        command, however many of its checks ask (protect, deploy, variables)."""
        key = slug.lower()
        if key not in self.configs:
            try:
                self.configs[key] = self._config(slug)
            except ValueError as e:
                self.configs[key] = e
        found = self.configs[key]
        if isinstance(found, ValueError):
            raise found
        return found

    def _config(self, slug: str) -> Any:
        if self.own and slug.lower() == self.own[0].lower():
            try:
                return json.loads(self.own[1].read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise ValueError(f"its {OWN} is not JSON ({e})") from e
        return remote_config(self.caller, slug)

    def protection(self, slug: str) -> dict:
        """`slug`'s protect entry, from its pubrules.json."""
        return protection_entry(slug, self.config(slug), f"its {OWN}")
