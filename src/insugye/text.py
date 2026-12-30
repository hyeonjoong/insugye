"""Small text helpers shared by the question builders, the grader and the linter."""

from __future__ import annotations

import re
import unicodedata

# File endings that mark a word as a file name.
EXT = (
    r"(?:py|pyi|ipynb|js|jsx|ts|tsx|mjs|cjs|json|jsonl|toml|yaml|yml|md|txt|rst|html|css|scss|sh|sql|rs|go|java|kt|swift|c|h"
    r"|cc|cpp|hpp|rb|php|lock|cfg|ini|env|csv|tsv|xml|vue|svelte|docx|xlsx|pptx|pdf|png|svg)"
)
SECRET = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk-[\w-]{16,}|[rs]k_(?:live|test)_\w{8,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|npm_\w{30,}|AIza[\w-]{30,}"
    r"|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}|hf_\w{20,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+)"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"
    r"|(?i:(?<=bearer ))[^\s'\"&]{6,}",
    re.S,
)
# A value after a telling name: any value after : or =, otherwise only one that mixes letters and digits.
NAMED = re.compile(
    r"((?:password|passwd|passphrase|secret|token(?!s|i)|(?:api|access|private)[ _-]?key|비밀번호|비번|암호|토큰)[\w-]*[\"']?"
    r"(?:\s*[:=](?!:)\s*[\"']?(?=[^\s'\"&,;]{6})|\s+(?:(?:is|to|must be|should be)\s+)?[\"']?(?=[^\s'\"&,;]{6})(?=\S*\d)(?=\S*[A-Za-z])))[^\s'\"&,;]+",
    re.I,
)


def hide_secrets(s: str) -> str:
    return NAMED.sub(r"\1[hidden]", SECRET.sub("[hidden]", s))


def norm(s: str) -> str:
    """Lower case, punctuation and spacing removed. For comparing wording."""
    return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFC", s).casefold()).split())


def has_words(text: str, words: str) -> bool:
    w = norm(words)
    return bool(w) and f" {w} " in f" {norm(text)} "


def has_exact(text: str, item: str) -> bool:
    """A path, command, branch or number as a whole token. 45 is in '45s' but not in '450' or '4.45'.
    A command with one more option is another command. Korean particles may follow directly: 'client.py를'."""
    def tidy(s: str) -> str:
        s = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", unicodedata.normalize("NFC", s))
        return " ".join(re.sub(r"[`\"']", "", s).replace("\\", "/").split()).casefold()

    text, item = tidy(text), tidy(item)
    if not item:
        return False
    if re.fullmatch(r"\d+(?:\.\d+)*%?", item):
        return re.search(rf"(?<![A-Za-z0-9_.]){re.escape(item)}(?!\d|\.\d)", text) is not None
    body = re.escape(item).replace(re.escape("[hidden]"), r"\S+")  # nobody can know a value that was blanked out
    letter = "[A-Za-z0-9_]" if item[-1].isascii() else r"\w"
    return re.search(rf"(?<![\w.-]){body}(?!{letter}|-|[./]{letter}| --?[a-z])", text) is not None


def _grams(s: str) -> set[str]:
    s = norm(s)
    return {s[i : i + 3] for i in range(max(1, len(s) - 2))}


def supported(said: str, note: str) -> bool:
    """Is this wording really in the note? Exact, or 70% of its three-letter pieces within two neighbouring lines or sentences."""
    if not norm(said):
        return False
    if has_words(note, said):
        return True
    want = _grams(said)
    parts = [p for p in re.split(r"\n+|(?<=[.!?])\s+", note) if p.strip()]
    return any(len(want & _grams(" ".join(parts[i : i + 2]))) / len(want) >= 0.7 for i in range(len(parts)))


def _untagged(text: str) -> str:
    """Without <tag>...</tag> blocks. By hand, because one pattern for it takes minutes on a long paste with many open tags."""
    out, at, never_closed = [], 0, set()
    for m in re.finditer(r"<([a-zA-Z][\w-]*)\b[^<>]*>", text):
        if m.start() < at or m[1] in never_closed:
            continue
        end = text.find(f"</{m[1]}>", m.end())
        if end < 0:
            never_closed.add(m[1])
            continue
        out += [text[at : m.start()], "\n"]
        at = end + len(m[1]) + 3
    return "".join(out) + text[at:]


def prose(text: str) -> list[str]:
    """Sentences a person typed. Code blocks, tagged blocks, quotes, tables and stack traces are skipped."""
    text = re.sub(r"```.*?(?:```|\Z)", "\n", text, flags=re.S)
    text = _untagged(text)
    out: list[str] = []
    for line in text.split("\n"):
        if re.match(r"\s*(?:>|\||\$ |at |File |Traceback)", line):
            continue
        for s in re.split(r"(?<=[.!?])\s+(?=\S)", re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line)):
            if s.strip() and s.strip() not in out:
                out.append(s.strip())
    return out


def long_enough(s: str, n: int) -> bool:
    """Korean says the same in about a third of the letters, so a Korean letter counts three times."""
    return len(s.encode("utf-8", "replace")) >= n and len(s) <= 300


def short(s: str, n: int = 240) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 3].rstrip() + "..."
