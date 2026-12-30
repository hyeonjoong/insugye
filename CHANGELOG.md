# Changelog

## 0.1.2 (2026-12-30)

- The line number after "source:" could be too high or too low by one or more: words that the agent said before an edit were given the line of the edit, and the result of a test run the line of its command. The number is now the line of the session file where the quoted text stands. Build an exam again to correct its numbers.
- README: the example for `lint` said 8 findings, but the files in `examples/` give 9.

## 0.1.1 (2026-12-30)

Wrong results that were fixed:

- "At least 3" in the note counted as right when the user had said "at most 3". The common words for limits, in English and Korean, are now compared, and when they point the other way a model decides from the whole sentence, or the fact is unclear with `--no-judge`.
- "38 of 41 passed" counted as right when all 41 tests had passed.
- Messages sent while the agent was working were not read, so instructions and corrections in them were missing from the exam.
- For `cargo test` only the last part of the suite was counted. An error in pytest ("39 passed, 1 error") was left out.
- "$1,200" was asked as the number 200, and "45, please" as "45,". The first is no longer asked as a number.

Crashes and hangs:

- `build` stopped with a traceback when the session contained half of an emoji.
- `build` could take minutes on a long pasted text with many open tags.
- `--agent ./script.sh` was not found, because the agent runs in another folder.
- An exam or note saved with a byte order mark, as some Windows editors do, was refused or read with an extra character.

## 0.1.0 (2026-12-30)

First release: build an exam from a Claude Code session or from the part before a compaction, ask a fresh agent that sees only the note, grade right, missing, wrong and unclear, drop questions that are answered without any note, report the lines to add, and lint a note without a model.
