"""Reading the JSON files the commands are given."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pubcli import BadData, NoInput


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise NoInput(f"{path} is not there") from None
    except (OSError, ValueError) as e:
        raise BadData(f"{path} can't be read as JSON: {e}") from None
