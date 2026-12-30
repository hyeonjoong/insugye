"""Read a Claude Code session file into a flat list of events."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .text import hide_secrets

DENIED = re.compile(r"doesn't want to (?:proceed|take this action)|permission to use|requires approval|hook (?:error|denied|blocked)|stopped because|was blocked", re.I)


class InputError(Exception):
    """Something the person can fix. Shown without a traceback."""


@dataclass
class Event:
    line: int
    kind: str  # user, agent, command, edit, choice, todo
    text: str
    ok: bool | None = None  # commands and edits: did it work. None when unknown or refused
    out: str = ""
    why: str = ""  # what the agent said just before
    out_line: int = 0  # the output and the words before it stand on lines of their own
    why_line: int = 0
    data: Any = None


@dataclass
class Session:
    events: list[Event] = field(default_factory=list)
    folder: str = ""
    branch: str = ""
    summaries: list[tuple[int, str, str]] = field(default_factory=list)  # (number of events before it, summary text, branch)


def _text(content: Any) -> str:
    if isinstance(content, list):
        content = "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict) and x.get("type") == "text")
    return hide_secrets(content) if isinstance(content, str) else ""


def _typed_meanwhile(d: Any) -> Any:
    """A message the user sent while the agent was working is stored as an attachment. Make it an ordinary one."""
    a = d.get("attachment") if isinstance(d, dict) and d.get("type") == "attachment" else None
    if not isinstance(a, dict) or a.get("type") != "queued_command" or a.get("commandMode") != "prompt":
        return d
    if isinstance(a.get("origin"), dict) and a["origin"].get("kind") != "human":
        return d
    return d | {"type": "user", "message": {"content": a.get("prompt")}}


def _records(path: Path):
    seen = set()
    with path.open(encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, 1):
            try:
                d = json.loads(line)
            except ValueError:
                continue  # a line cut off while the session is still being written
            if "\\ud" in line.lower():  # half of an emoji, left by a cut text, cannot be written to a file
                d = json.loads(re.sub(r"[\ud800-\udfff]", "\ufffd", json.dumps(d, ensure_ascii=False)))
            d = _typed_meanwhile(d)
            if not isinstance(d, dict) or d.get("type") not in ("user", "assistant") or d.get("isSidechain") or d.get("isMeta"):
                continue
            if d.get("uuid") in seen:
                continue  # resumed sessions repeat records
            if d.get("uuid"):
                seen.add(d["uuid"])
            yield n, d


def read(path: Path) -> Session:
    s = Session()
    calls: dict[str, Event] = {}
    tasks: dict[str, dict] = {}
    said, said_at = "", 0
    for n, d in _records(path):
        s.folder = s.folder or str(d.get("cwd") or "")
        s.branch = str(d.get("gitBranch") or s.branch)
        content = (d.get("message") or {}).get("content")
        if d.get("isCompactSummary"):
            s.summaries.append((len(s.events), _text(content), s.branch))
            continue
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if d["type"] == "user":
            results = [b for b in blocks if b.get("type") == "tool_result"]
            for b in results:
                _result(s, n, b, d.get("toolUseResult"), calls, tasks)
            t = "" if results else _text(content)
            if t.strip() and not re.match(r"\s*(?:<(?:command-|local-command|task-notification|system-reminder)|\[Request interrupted)", t):
                s.events.append(Event(n, "user", t))
                said = ""
            continue
        for b in blocks:
            if b.get("type") == "text" and str(b.get("text", "")).strip():
                said, said_at = _text([b]), n
                s.events.append(Event(n, "agent", said))
            elif b.get("type") == "tool_use":
                _call(s, n, b, said, said_at, calls, tasks)
    return s


def _call(s: Session, n: int, b: dict, said: str, said_at: int, calls: dict[str, Event], tasks: dict[str, dict]) -> None:
    name, i = b.get("name"), b.get("input")
    if not isinstance(i, dict):
        return
    e = None
    if name in ("Bash", "PowerShell"):
        e = Event(n, "command", hide_secrets(str(i.get("command", ""))), why=said, why_line=said_at)
    elif name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        e = Event(n, "edit", str(i.get("file_path") or i.get("notebook_path") or ""), why=said, why_line=said_at)
    elif name == "AskUserQuestion":
        e = Event(n, "choice", "")
    elif name == "TodoWrite" and isinstance(i.get("todos"), list):
        s.events.append(Event(n, "todo", "", data=[(hide_secrets(str(t.get("content", ""))), str(t.get("status", ""))) for t in i["todos"] if isinstance(t, dict)]))
    elif name == "TaskCreate":
        e = Event(n, "task", hide_secrets(str(i.get("subject", ""))))
    elif name == "TaskUpdate" and str(i.get("taskId")) in tasks:
        tasks[str(i["taskId"])]["status"] = str(i.get("status") or tasks[str(i["taskId"])]["status"])
        _snapshot(s, n, tasks)
    if e:
        calls[str(b.get("id"))] = e
        if e.kind not in ("task", "choice"):
            s.events.append(e)


def _snapshot(s: Session, n: int, tasks: dict[str, dict]) -> None:
    s.events.append(Event(n, "todo", "", data=[(t["subject"], t["status"]) for t in tasks.values() if t["status"] != "deleted"]))


def _result(s: Session, n: int, b: dict, extra: Any, calls: dict[str, Event], tasks: dict[str, dict]) -> None:
    e = calls.get(str(b.get("tool_use_id")))
    if e is None:
        return
    e.out, e.out_line = _text(b.get("content")), n
    e.ok = not b.get("is_error")
    if b.get("is_error") and DENIED.search(e.out[:400]):
        e.ok = None
    if e.kind == "choice" and isinstance(extra, dict) and isinstance(extra.get("answers"), dict):
        s.events.append(Event(n, "choice", "", ok=True, data=[(hide_secrets(str(q)), hide_secrets(str(a))) for q, a in extra["answers"].items() if a]))
    if e.kind == "task" and (m := re.search(r"#(\w+)", e.out)):
        tasks[m[1]] = {"subject": e.text, "status": "pending"}
        _snapshot(s, n, tasks)


def cut_at_compaction(s: Session, which: int) -> str:
    """Keep only what came before compaction number `which` (1 is the first, -1 the last). Returns its summary."""
    if not s.summaries:
        raise InputError("This session was never compacted, so there is no summary to test.")
    try:
        if which == 0:
            raise IndexError
        end, note, s.branch = s.summaries[which - 1 if which > 0 else which]
    except IndexError:
        raise InputError(f"There is no compaction number {which}. This session has {len(s.summaries)}.") from None
    s.events = s.events[:end]
    return note
