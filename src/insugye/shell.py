"""Read shell lines just well enough to name the command that mattered."""

from __future__ import annotations

import re

SETUP = {"cd", "export", "source", ".", "echo", "mkdir", "set", "true", "sleep", "pwd", "printf"}
LOOKING = {
    "grep", "rg", "ls", "cat", "find", "test", "[", "[[", "diff", "which", "head", "tail", "sed", "awk", "wc", "jq",
    "stat", "file", "command", "type", "cmp", "for", "while", "if", "kill", "pkill",
}
LOOKING_GIT = {"diff", "status", "log", "grep", "show", "branch", "rev-parse", "ls-files"}
TESTS = re.compile(
    r"(?:^|\s|/)(?:pytest|tox|nox|jest|vitest|rspec|phpunit|ctest)(?:\s|$)|\bunittest\b|\b(?:npm|pnpm|yarn|bun|cargo|go|make|dotnet|mvn|gradlew?|swift|deno|mix|rake)\s+(?:run\s+)?test\b[\w:-]*"
)


def segments(command: str) -> list[list[str]]:
    """Commands joined by && || ; or newline, each split into its pipeline parts. Quotes are respected."""
    command = re.split(r"<<-?\s*['\"]?\w+", command, maxsplit=1)[0].replace("\\\n", " ")
    out, pipe, cur, quote, i = [], [], "", "", 0
    while i < len(command):
        c = command[i]
        if quote:
            cur += c
            if c == "\\" and quote == '"' and i + 1 < len(command):
                cur += command[i + 1]
                i += 1
            elif c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
            cur += c
        elif c == "\\" and i + 1 < len(command):
            cur += command[i : i + 2]
            i += 1
        elif c in ";\n" or command[i : i + 2] in ("&&", "||"):
            out.append([*pipe, cur])
            pipe, cur = [], ""
            i += c in "&|"
        elif c == "|":
            pipe.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append([*pipe, cur])
    return [[_clean(p) for p in s] for s in out if _clean(s[0])]


def _clean(s: str) -> str:
    s = re.sub(r"\s\d?>>?\s*(?:&\d|\S+)", " ", s + " ")
    return " ".join(s.split()).strip("&() ")


def words(part: str) -> list[str]:
    """The words of a command without leading VAR=value settings."""
    w = part.split()
    while w and re.match(r"\w+=", w[0]):
        w.pop(0)
    return w


def test_command(command: str) -> str | None:
    """The part of a shell line that runs tests, without cd, pipes and redirections."""
    for seg in segments(command):
        w = words(re.sub(r"'[^']*'|\"[^\"]*\"", "QUOTED", seg[0]))  # "pytest" inside a quoted text is not a test run
        if {"--version", "--help", "--collect-only", "--co"} & set(w):
            continue
        if w and w[0] not in SETUP | LOOKING | {"git", "pip", "pip3"} and "install" not in w and "add" not in w and TESTS.search(" ".join(w)):
            return seg[0]
    return None


def failed_command(command: str) -> str | None:
    """The one command that must have failed, or None when the line does not tell which part it was."""
    main = [s[0] for s in segments(command) if words(s[0]) and words(s[0])[0] not in SETUP]
    if len(main) != 1 or len(main[0]) > 120 or test_command(command):
        return None
    w = words(main[0])
    if w[0] in LOOKING or (w[0] == "git" and len(w) > 1 and w[1] in LOOKING_GIT) or (len(w) > 1 and w[1] in ("-c", "-e", "-")):
        return None
    return main[0]


def test_counts(output: str) -> tuple[int, int] | None:
    """(passed, failed) from the last summary of pytest, jest, vitest, cargo or unittest output. Errors count as failed."""
    if parts := re.findall(r"^\s*test result: .*?\b(\d+) passed; (\d+) failed", output, re.M):  # cargo: one line for each part of the suite
        return sum(int(p) for p, _ in parts), sum(int(f) for _, f in parts)
    passed, failed = re.findall(r"\b(\d+) passed\b", output), re.findall(r"\b(\d+) failed\b", output)
    if passed or failed:
        # The last line that has a count is the total. Take both numbers from it.
        last = [x for x in output.splitlines() if re.search(r"\b\d+ (?:passed|failed)\b", x)][-1]
        p, f = re.search(r"\b(\d+) passed\b", last), re.search(r"\b(\d+) failed\b", last) or re.search(r"\b(\d+) errors?\b", last)
        return int(p[1]) if p else 0, int(f[1]) if f else 0
    ran = re.findall(r"\bRan (\d+) tests?\b", output)
    if ran:
        bad = sum(int(n) for n in re.findall(r"\b(?:failures|errors)=(\d+)", output.rsplit("Ran ", 1)[1]))
        return int(ran[-1]) - bad, bad
    return None
