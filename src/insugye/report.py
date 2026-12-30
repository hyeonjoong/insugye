"""Turn a graded exam into text: what misleads, what is missing, and the lines to add."""

from __future__ import annotations

from typing import Any

from .text import short


def _source(r: dict) -> str:
    s = r["source"]
    if s["who"] == "git":
        return f"   source: {s['quote']}"
    return f'   source: line {s["line"]}, {s["who"]}: "{s["quote"]}"'


def score(d: dict[str, Any]) -> str:
    c = d["counts"]
    n = sum(c.values())
    return f"{c['right']} of {n} facts right, {c['missing']} missing, {c['wrong']} wrong, {c['unclear']} unclear"


def lines_to_add(d: dict[str, Any]) -> list[str]:
    """One line per gap, the misleading ones first, without repeats."""
    rows = sorted((r for r in d["facts"] if r["verdict"] in ("wrong", "missing")), key=lambda r: r["verdict"] != "wrong")
    return list(dict.fromkeys(r["add"] for r in rows))


def report(d: dict[str, Any]) -> str:
    out = [f"{d.get('note', 'note')}: {score(d)}"]
    if d["guessable"]:
        out.append(f"Dropped, because they were answered correctly without any note: {'; '.join(short(x, 80) for x in d['guessable'])}")
    if not d["control"]:
        out.append("The control without a note was skipped, so some right answers may be guesses.")
    if d["not_asked"]:
        out.append(f"{d['not_asked']} more facts were found in the session but not asked.")
    wrong = [r for r in d["facts"] if r["verdict"] == "wrong"]
    if wrong or d["changed_according_to_note_only"]:
        out += ["", "The note misleads. Fix these first."]
        for i, r in enumerate(wrong, 1):
            out += [f"{i}. {r['question']}", f"   from the note: {short(r['answer'])}", f"   in the session: {short(r['expected'])}", _source(r)]
            out += [f"   {r['remark']}"] if r["remark"] else []
        for x in d["changed_according_to_note_only"]:
            out.append(f"- {x} was understood to be a changed file. The session shows no edit or command that names it.")
    missing: dict[str, dict] = {}
    for r in d["facts"]:
        if r["verdict"] == "missing":
            missing.setdefault(r["add"], r)
    if missing:
        out += ["", "Missing. Lines to add:"]
        for i, (line, r) in enumerate(missing.items(), 1):
            out += [f"{i}. {line}", _source(r)]
            out += [f"   {r['remark']}"] if r["remark"] else []
    unclear = [r for r in d["facts"] if r["verdict"] == "unclear"]
    if unclear:
        out += ["", "Unclear. Not counted as right:"]
        for i, r in enumerate(unclear, 1):
            out += [f"{i}. {short(r['question'])}", f"   from the note: {short(r['answer']) or '(nothing)'}", f"   in the session: {short(r['expected'])}", f"   {r['remark']}"]
    if not (wrong or missing or unclear or d["changed_according_to_note_only"]):
        out += ["", "No gaps found among the facts that were asked."]
    return "\n".join(out)
