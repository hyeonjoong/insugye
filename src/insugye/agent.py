"""Run the agent command. It gets the prompt on standard input, an empty folder and nothing else."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from typing import Any

DEFAULT = 'claude -p --tools "" --strict-mcp-config --setting-sources "" --output-format json'


class AgentError(Exception):
    pass


class BadReply(AgentError):
    """An answer came, but not in the form that was asked for."""


class Agent:
    def __init__(self, command: str = DEFAULT, timeout: int = 300):
        self.command, self.timeout, self.calls = command, timeout, 0
        words = shlex.split(command, posix=os.name != "nt")
        if os.name == "nt":  # keeps backslashes in paths
            words = [w[1:-1] if len(w) > 1 and w[0] == w[-1] == '"' else w for w in words]
        found = shutil.which(words[0]) if words else None
        if not found:
            raise AgentError(f"The agent command was not found: {words[0] if words else '(empty)'}. Set another one with --agent.")
        if "{prompt}" in command and found.lower().endswith((".cmd", ".bat")):
            raise AgentError(f"{words[0]} is a batch file, and Windows would run parts of a prompt given as an argument. Leave out {{prompt}}, so that it goes to standard input.")
        self.words = [os.path.abspath(found), *words[1:]]  # it runs in another folder

    def ask(self, prompt: str) -> str:
        self.calls += 1
        args = [w.replace("{prompt}", prompt) for w in self.words]
        stdin = "" if "{prompt}" in self.command else prompt
        with tempfile.TemporaryDirectory(prefix="insugye-") as empty:
            try:
                p = subprocess.run(args, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=self.timeout, cwd=empty)
            except subprocess.TimeoutExpired:
                raise AgentError(f"The agent did not answer within {self.timeout} seconds.") from None
            except OSError as e:
                raise AgentError(f"The agent could not be started: {e}") from None
        out = p.stdout.strip()
        try:
            d = json.loads(out)
        except ValueError:
            d = None
        if isinstance(d, dict) and "result" in d:  # claude --output-format json
            if d.get("is_error"):
                raise AgentError(f"The agent reported an error: {str(d['result'])[:300]}")
            return str(d["result"])
        if p.returncode:
            raise AgentError(f"The agent stopped with code {p.returncode}: {(p.stderr.strip() or out)[-300:]}")
        return out


def data(text: str) -> str:
    """Text to put between tags in a prompt. It cannot close the tag and go on as if it were the prompt."""
    return re.sub(r"<(?=/?\s*(?:note|transcript)\b)", "< ", text, flags=re.I)


def find_json(text: str) -> dict[str, Any]:
    """The first JSON object in a reply, with or without a code fence or a sentence before it."""
    at = text.find("{")
    while at >= 0:
        try:
            d, _ = json.JSONDecoder().raw_decode(text[at:])
            if isinstance(d, dict):
                return d
        except ValueError:
            pass
        at = text.find("{", at + 1)
    raise BadReply("The agent did not answer with JSON.")
