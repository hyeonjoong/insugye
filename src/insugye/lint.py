"""Check a note without any model: names that do not exist, vague words, missing sections."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .shell import segments, words
from .text import EXT

PATH = re.compile(rf"(?<![\w/.@:<>{{}}*~-])((?:~|\.{{1,2}})?/?(?:[\w.@+-]+/)*[\w.@+-]*\.{EXT})(?![A-Za-z0-9_/*])")
FOLDER = re.compile(r"(?<![\w/.@:<>{}*-])((?:[\w.@+-]+/)+)(?=[\s`'\"),.;:]|$)")
NOT_A_FILE = re.compile(rf"(?!\.env$)\.{EXT}$|(?:node|next|vue|nuxt|express|three|d3|react|chart|p5|moment|ember)\.js$|[\w-]+\.(?:com|org|net|io|dev|ai)/", re.I)
GONE = re.compile(
    r"\b(?:removed?|deleted?|renamed?|moved|no longer|does not exist|doesn't exist|not yet|to be created|will (?:be )?(?:create|add|write)"
    r"|(?:create|add|write) (?:a |the )?(?:new )?(?:file )?`)|삭제|지웠|없앴|옮겼|아직 없|(?:만들|쓸|추가할|작성할|생성할) (?:것|예정|파일)",
    re.I,
)
VAGUE = [
    (r"\b(?:fixed|solved|resolved) (?:the|a|some|this|that|all)?\s*(?:\w+ )?(?:bugs?|issues?|problems?|errors?)\b"
     r"|버그(?:를|는)?\s*(?:수정|고침|고쳤|해결)|문제(?:를|는)?\s*해결", "which one, where, and what was the cause"),
    (r"\b(?:should|seems? to|probably|appears? to) (?:now )?(?:work|pass|be (?:fine|ok|fixed))\w*\b|아마\s?(?:될|동작)", "was it checked, and with which command"),
    (r"\bworks? (?:now|fine|well|great)\b|\ball good\b|잘\s?(?:됨|된다|돌아감|동작)", "what was run and what it showed"),
    (r"\b(?:some|various|several|a few|a couple of|many|other) (?:\w+ )?(?:files?|changes|things|issues|tests?|places|improvements|tweaks|fixes)\b|여러\s?(?:파일|곳)|몇몇|이것저것", "name them"),
    (r"\b(?:mostly|almost|nearly|more or less|basically) (?:done|finished|complete|working|ready)\b|거의\s?(?:다|끝|완료)", "what is left"),
    (r"\b(?:as (?:discussed|mentioned|agreed|before)|see above|the usual (?:way|command|place)|like (?:last time|before))\b"
     r"|아까|앞에서\s?말한|위에서\s?말한|저번처럼", "the next session cannot see that conversation"),
    (r"\b(?:cleaned up|improved|refactored|tidied|tweaked) (?:the |some )?(?:code|things|stuff|it)\b|코드\s?(?:정리|개선)", "what changed and why"),
    (r"\betc\.|\band so on\b|\band more\b|등등", "finish the list"),
]
SECTIONS = {
    "goal": r"goal|objective|purpose|task|request|intent|overview|context|summary|목표|목적|배경|개요|요청",
    "constraints from the user": r"constraint|rule|instruction|must|do not|don't|never|limit|requirement|preference|제약|규칙|지시|금지|주의|하지 말",
    "changed files": r"files?|changes|changed|what was done|done|completed|progress|code|파일|변경|한 일|진행",
    "how to run the tests": r"tests?|testing|verif\w+|check|run|commands?|how to|테스트|검증|확인|실행|명령",
    "what was tried and failed": r"fail\w*|tried|did not work|didn't work|dead ends?|rejected|abandoned|errors?|attempts?|실패|시도|안 된|안 됨|오류",
    "open problems and next step": r"next|open|todo|to do|remaining|pending|left|unfinished|problems?|issues?|questions?|다음|남은|미해결|할 일|열린",
}


def git(repo: Path, *args: str) -> str | None:
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def repo_state(repo: Path) -> dict[str, Any] | None:
    """Branch and uncommitted files, or None when this is not a git repository."""
    status = git(repo, "status", "--porcelain=v1", "--untracked-files=all")
    if status is None:
        return None
    files = [x[3:].split(" -> ")[-1].strip('"') for x in status.splitlines()]
    return {"branch": (git(repo, "symbolic-ref", "--short", "-q", "HEAD") or "").strip(), "uncommitted": files}


def lint(note: str, repo: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Findings, and a list of checks that could not be made."""
    found: list[dict[str, Any]] = []
    skipped = []
    is_git = git(repo, "rev-parse", "--git-dir") is not None
    if not is_git:
        skipped.append(f"{repo} is not a git repository, so branches and commits were not checked.")
    names = _names(repo)

    def add(n: int, kind: str, text: str) -> None:
        if not any(f["text"] == text for f in found):
            found.append({"line": n, "kind": kind, "text": text})

    fence, here = None, ""
    for n, line in enumerate(note.splitlines(), 1):
        if here:  # inside cat <<EOF, up to the closing word
            here = "" if line.strip() in (here, "```") else here
            if line.strip() != "```":
                continue
        if m := re.match(r"\s*```\s*(\w*)", line):
            fence = None if fence is not None else m[1].lower()
            continue
        if fence is None:
            for text in _vague(line):
                add(n, "vague", text)
        if fence in (None, "", "bash", "sh", "shell", "zsh", "console"):
            if fence is not None and (m := re.search(r"<<-?\s*['\"]?(\w+)", line)):
                here = m[1]
            if not GONE.search(line) and not re.match(r'\s*(?:File "|at )', line):  # lines of a stack trace name files of other places
                for p in _paths(line):
                    hint = _absent(p, repo, names)
                    if hint is not None:
                        add(n, "path", f"{p} does not exist.{hint}")
            for cmd in [line] if fence is not None else re.findall(r"`([^`]+)`", line):
                for text in _command(re.sub(r"^\s*\$ ", "", cmd), repo, listed=fence in ("bash", "sh", "shell", "zsh")):
                    add(n, "command", text)
        if is_git and fence is None:
            for b in _branches(line):
                if not any(git(repo, "rev-parse", "--verify", "--quiet", r + b) for r in ("refs/heads/", "refs/remotes/", "refs/remotes/origin/")):
                    add(n, "branch", f"There is no branch {b}.")
            for c in re.findall(r"(?<![\w/.#-])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}(?![\w/.-]\w|\w)", line):
                if git(repo, "cat-file", "-e", c + "^{commit}") is None:
                    add(n, "commit", f"There is no commit {c}.")
    heads = " \n ".join(_headings(note))
    for name, words_ in SECTIONS.items():
        if not re.search(rf"(?<![a-z])(?:{words_})s?(?![a-z])", heads, re.I):
            found.append({"line": 0, "kind": "section", "text": f"No heading or label about {name}."})
    return found, skipped


def _headings(note: str) -> list[str]:
    out = []
    for line in note.splitlines():
        if line.lstrip().startswith("#"):
            out.append(line.lstrip("# "))
        elif m := re.match(r"\s*(?:[-*]\s+|\d+[.)]\s+)?\**([^:`]{2,60}?)\**\s*:(?:\s|\**\s|$)", line):
            if len(m[1].split()) <= 7:
                out.append(m[1])
        elif re.fullmatch(r"\s*\*\*[^*]{2,60}\*\*\s*", line):
            out.append(line.strip(" *"))
    return out


def _vague(line: str) -> list[str]:
    detailed = re.search(r"`[^`]+`|\d", re.sub(r"^\s*\d+[.)]\s", "", line)) or PATH.search(line)
    out, end = [], -1
    for i, (pattern, ask) in enumerate(VAGUE):
        m = re.search(pattern, line, re.I)
        if m and m.start() >= end and (not detailed or i in (5, 7)):  # a named file or a number answers the question, except for these two
            out.append(f'"{m[0]}" is vague: {ask}.')
            end = m.end()
    return out


def _names(repo: Path) -> dict[str, list[str]]:
    listed = git(repo, "ls-files", "--cached", "--others", "--exclude-standard")
    if listed is None:
        rows = []
        for i, p in enumerate(repo.rglob("*")):
            if i > 20000:
                break
            rows.append(p.relative_to(repo).as_posix())
    else:
        rows = [x for x in listed.splitlines() if (repo / x).exists()]
    out: dict[str, list[str]] = {}
    for x in rows:
        out.setdefault(x.rsplit("/", 1)[-1], []).append(x)
    return out


def _paths(line: str) -> list[str]:
    line = re.sub(r"\w+://\S+", " ", line).replace("\\", "/")
    return [p for p in dict.fromkeys(PATH.findall(line) + FOLDER.findall(line)) if not NOT_A_FILE.match(p)]


def _absent(p: str, repo: Path, names: dict[str, list[str]]) -> str | None:
    """None when the path exists, otherwise a hint, which may be empty."""
    try:
        if (Path(p).expanduser() if p.startswith("~") else repo / p).exists():
            return None
    except (OSError, RuntimeError):
        return None
    same = names.get(p.rstrip("/").rsplit("/", 1)[-1], [])
    if same and "/" not in p:
        return None  # a bare file name that exists somewhere in the project
    return f" Did you mean {same[0]}?" if same else ""


def _command(cmd: str, repo: Path, listed: bool) -> list[str]:
    out = []
    for seg in segments(cmd):
        w = words(seg[0])
        if not w or w[0].startswith("#"):
            continue
        prog = w[0].strip("'\"")
        if listed and re.fullmatch(r"[A-Za-z][\w.+-]*", prog) and not shutil.which(prog) and prog not in BUILTIN:
            out.append(f"The command {prog} was not found on this machine.")
        script = w[2] if w[:2] in (["npm", "run"], ["pnpm", "run"], ["yarn", "run"], ["bun", "run"]) and len(w) > 2 else None
        if script and (have := _scripts(repo)) is not None and script not in have:
            out.append(f"package.json has no script {script}.")
        if prog == "make" and len(w) == 2 and re.fullmatch(r"[\w-]+", w[1]):
            file = next((repo / f for f in ("GNUmakefile", "makefile", "Makefile") if (repo / f).is_file()), None)
            if file is None:
                out.append(f"There is no Makefile for make {w[1]}.")
            else:
                text = file.read_text(encoding="utf-8", errors="replace")
                if not re.search(rf"^(?:[\w.-]+ )*{re.escape(w[1])}(?: [\w. -]+)?\s*:(?!=)", text, re.M) and not re.search(r"^(?:-?include\b|[^\s:]*%[^:]*:)", text, re.M):
                    out.append(f"The Makefile has no target {w[1]}.")
    return out


BUILTIN = {
    "cd", "export", "source", "echo", "set", "alias", "unset", "eval", "exec", "read", "test", "then", "do", "done", "fi", "if", "for", "while", "else",
    "time", "ulimit", "wait", "exit", "true", "false", "type", "command", "function", "return", "local", "pwd", "case", "esac", "printf", "umask", "trap", "until", "in",
}


def _scripts(repo: Path) -> set[str] | None:
    try:
        s = json.loads((repo / "package.json").read_text(encoding="utf-8")).get("scripts", {})
        return set(s) if isinstance(s, dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def _branches(line: str) -> list[str]:
    name = r"([A-Za-z0-9][\w./-]*[\w])"
    found = re.findall(
        rf"\bbranch\b(?: is| named| called|:)?\s+`{name}`|`{name}`\s+branch\b|^\W*branch:\s*{name}\s*$|\bgit (?:checkout|switch) {name}\s*`"
        rf"|브랜치(?:는|:)?\s*`{name}`|`{name}`\s*브랜치",
        line,
        re.I,
    )
    return list(dict.fromkeys(x for row in found for x in row if x and not re.search(rf"\.{EXT}$", x)))
