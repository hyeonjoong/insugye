from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .agent import DEFAULT, Agent, AgentError
from .build import add_model_questions, build, load_exam
from .exam import ask, control
from .files import read_json, read_text, refuse_existing, write_json
from .lint import lint, repo_state
from .report import lines_to_add, report, score
from .transcript import InputError, cut_at_compaction, read


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="insugye", description="An exam for handoff notes: what would the next session not know?")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def cmd(name: str, text: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, help=text, description=text)

    def agent(p: argparse.ArgumentParser) -> None:
        p.add_argument("--agent", default=DEFAULT, metavar="CMD", help="command that answers a prompt given on standard input, or in place of {prompt} (default: %(default)s)")
        p.add_argument("--timeout", type=int, default=300, metavar="SECONDS", help="for one agent call (default: %(default)s)")

    p = cmd("build", "make an exam from a session")
    p.add_argument("session", type=Path, help="Claude Code session file (.jsonl)")
    p.add_argument("-o", "--out", type=Path, default=Path("exam.json"), help="default: %(default)s")
    p.add_argument("--repo", type=Path, help="also ask about the branch and the uncommitted files of this repository")
    p.add_argument("--compaction", type=int, metavar="N", help="use only what came before compaction N (1 is the first, -1 the last)")
    p.add_argument("--save-note", type=Path, metavar="FILE", help="with --compaction: save the summary, so that it can be tested as a note")
    p.add_argument("--model", action="store_true", help="also let the agent write questions. Each has to quote the session, which is checked")
    agent(p)
    p = cmd("ask", "let a fresh agent take the exam with nothing but the note")
    p.add_argument("exam", type=Path)
    p.add_argument("note", type=Path)
    p.add_argument("-o", "--out", type=Path, help="result file (default: NOTE.result.json next to the note)")
    p.add_argument("--no-control", action="store_true", help="do not ask the questions without a note first")
    p.add_argument("--no-judge", action="store_true", help="never let a model compare wording. Such answers stay unclear")
    p.add_argument("--judge", metavar="CMD", help="another agent command for comparing wording")
    agent(p)
    p = cmd("report", "show the gaps of one or more results")
    p.add_argument("result", type=Path, nargs="+")
    p.add_argument("--lines", action="store_true", help="print only the lines to add to the note")
    p = cmd("lint", "check a note without any model")
    p.add_argument("note", type=Path)
    p.add_argument("--repo", type=Path, default=Path("."), help="the project the note is about (default: this folder)")
    p.add_argument("--json", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = parser()
    a = ap.parse_args(argv)
    if a.cmd == "build" and a.save_note and a.compaction is None:
        ap.error("--save-note needs --compaction")
    try:
        return {"build": _build, "ask": _ask, "report": _report, "lint": _lint}[a.cmd](a)
    except (InputError, AgentError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


def _build(a: argparse.Namespace) -> int:
    for f in filter(None, (a.out, a.save_note)):
        refuse_existing(f)
    s = read(a.session)
    if not s.events:
        raise InputError(f"{a.session} has no messages in the form of a Claude Code session.")
    note = cut_at_compaction(s, a.compaction) if a.compaction is not None else ""
    repo = repo_state(a.repo) if a.repo else None
    if a.repo and repo is None:
        raise InputError(f"{a.repo} is not a git repository.")
    exam = build(s, repo) | {"session": a.session.name}
    if a.model:
        kept, refused = add_model_questions(exam, s, Agent(a.agent, a.timeout))
        print(f"The model wrote {kept + len(refused)} questions, {kept} were kept." + "".join(f"\n  refused: {x}" for x in refused))
    if not exam["questions"]:
        raise InputError("Nothing to ask about was found in this session. Try --model, or --repo for the state of the project.")
    write_json(a.out, exam)
    if a.save_note:
        a.save_note.write_text(note + "\n", encoding="utf-8")
        print(f"Saved the compaction summary to {a.save_note}")
    kinds: dict[str, int] = {}
    for q in exam["questions"]:
        kinds[q["kind"]] = kinds.get(q["kind"], 0) + len(q["facts"])
    print(f"Wrote {a.out}: {len(exam['questions'])} questions about {sum(kinds.values())} facts ({', '.join(f'{k} {n}' for k, n in kinds.items())})")
    print("Look through it and delete questions that do not matter. It contains passages from the session.")
    return 0


def _ask(a: argparse.Namespace) -> int:
    exam, note = load_exam(a.exam), read_text(a.note)
    if not note.strip():
        raise InputError(f"{a.note} is empty.")
    out = a.out or a.note.with_name(a.note.name + ".result.json")
    if out.exists() and not _is_result(out):
        refuse_existing(out)
    agent = Agent(a.agent, a.timeout)
    judge = None if a.no_judge else Agent(a.judge or a.agent, a.timeout)
    if a.no_control:
        exam.pop("control", None)
    elif exam.get("control", {}).get("agent") != a.agent:
        easy = control(exam, agent, judge)
        exam["control"] = {"agent": a.agent, "guessable": easy}
        write_json(a.exam, exam)
        print(f"Control without a note: {len(easy)} of {sum(len(q['facts']) for q in exam['questions'])} facts were guessed and are dropped.")
    result = {"note": a.note.name} | ask(exam, note, agent, judge)
    write_json(out, result)
    print(f"{a.note.name}: {score(result)}")
    print(f"Wrote {out}. See the gaps with: insugye report {out}")
    return 0


def _is_result(path: Path) -> bool:
    """An older result may be replaced, anything else may not."""
    try:
        return read_json(path).get("insugye_result") == 1
    except (InputError, OSError):
        return False


def _report(a: argparse.Namespace) -> int:
    results = []
    for f in a.result:
        d = read_json(f)
        if d.get("insugye_result") != 1:
            raise InputError(f"{f} is not a result. Make one with: insugye ask exam.json NOTE")
        results.append(d)
    if a.lines:
        print("\n".join(dict.fromkeys(f"- {x}" for d in results for x in lines_to_add(d))))
    else:
        print("\n\n".join(report(d) for d in results))
    return 0


def _lint(a: argparse.Namespace) -> int:
    if not a.repo.is_dir():
        raise InputError(f"{a.repo} is not a folder.")
    found, skipped = lint(read_text(a.note), a.repo)
    if a.json:
        print(json.dumps({"findings": found, "skipped": skipped}, ensure_ascii=False, indent=1))
        return 1 if found else 0
    for f in found:
        print(f"{a.note.name}:{f['line']}: {f['kind']}: {f['text']}" if f["line"] else f"{a.note.name}: {f['kind']}: {f['text']}")
    for x in skipped:
        print(x)
    print(f"{len(found)} findings." if found else "No findings. This says nothing about what the note leaves out.")
    return 1 if found else 0
