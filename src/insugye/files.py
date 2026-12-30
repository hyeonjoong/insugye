from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .transcript import InputError


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")  # some editors on Windows add a mark at the start
    except UnicodeDecodeError:
        raise InputError(f"{path} is not a UTF-8 text file.") from None


def read_json(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(read_text(path))
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON: {e}") from None
    if not isinstance(d, dict):
        raise InputError(f"{path} does not have the expected form.")
    return d


def write_json(path: Path, d: dict[str, Any]) -> None:
    """Written beside the target and moved into place, so that nobody reads half a file."""
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        part.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def refuse_existing(path: Path) -> None:
    if path.exists():
        raise InputError(f"{path} exists already and is not overwritten. Choose another name or delete it first.")
