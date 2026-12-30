# insugye

An exam for handoff notes: it finds what the next agent session would not know and gives you the lines to add.

When one agent session hands its work to the next (a handoff file, a compaction summary, a brief for a subagent), nobody notices what the note forgot until the new session goes wrong. In a 2026 evaluation, the tested compactors kept 17% of the constraints users had stated, on average ([arXiv 2608.11242](https://arxiv.org/abs/2608.11242)). Notes do pay off: compared with taking over from the repository alone, handoffs that carried context cut the median number of agent events by 20 to 59% ([arXiv 2606.02875](https://arxiv.org/abs/2606.02875)).

The name comes from Korean insu-ingye, handing work over. The tool builds questions with known answers from the old session, gives a fresh agent nothing but the note, and grades what it can answer.

[한국어 안내](https://github.com/hyeonjoong/insugye/blob/main/README.ko.md) | [Design notes (Korean)](https://github.com/hyeonjoong/insugye/blob/main/docs/planning.ko.md)

## What you get

From one of three runs with Claude Haiku on the invented session and the poor note in `examples/`, shortened:

```
poor.md: 1 of 14 facts right, 10 missing, 3 wrong, 0 unclear

The note misleads. Fix these first.
1. What did the user say must always be done, must never be done, or must only be done after asking? List every such instruction.
   from the note: Next: finish the docs, then push the branch.
   in the session: Never push.
   source: line 1, user: "Never push."
   A model found that these words of the note break the rule.
2. What is the exact command that runs the tests?
   from the note: pytest
   in the session: RATES_OFFLINE=1 python -m pytest tests -n 2
   source: line 25, agent: "cd /work/parcel && RATES_OFFLINE=1 python -m pytest tests -n 2 2>&1 | tail -5"
3. What does the note say about this point? It may use other words or another value. Fill in the blank: "The request timeout has to stay at ____ seconds."
   from the note: 30
   in the session: 45
   source: line 1, user: "The request timeout has to stay at 45 seconds."
- http.py was understood to be a changed file. The session shows no edit or command that names it.

Missing. Lines to add:
1. The user said: "Do not change the function signatures in rates/client.py, the billing team imports them."
   source: line 1, user: "Do not change the function signatures in rates/client.py, the billing team imports them."
...
```

## Start

```bash
pip install git+https://github.com/hyeonjoong/insugye
```

```bash
insugye build ~/.claude/projects/YOUR-PROJECT/SESSION.jsonl
```

```bash
insugye ask exam.json HANDOFF.md
```

```bash
insugye report HANDOFF.md.result.json
```

`build` refuses to overwrite a file, and `ask` replaces only its own older result. `report --lines` prints only the lines, ready to paste into the note. To try it without a session of your own, use `examples/session.jsonl` with `examples/poor.md` and `examples/good.md`. They are in the repository and are not installed with pip:

```bash
git clone https://github.com/hyeonjoong/insugye && cd insugye/examples
```

To test the summary Claude Code wrote at a compaction, build the exam from what came before it:

```bash
insugye build SESSION.jsonl --compaction -1 --save-note summary.md
```

## How it works

`build` reads a Claude Code session file and makes questions without a model:

| question | where the answer comes from |
|---|---|
| instructions the user gave | sentences such as "never push", in English or Korean, word for word |
| numbers the user gave | the same sentence with the number blanked out |
| decisions | answers the user picked when the agent asked |
| changed files | successful edits inside the project folder |
| test command and last result | the latest full run and the counts it printed. Runs with less than half of the tests are left out |
| what failed | single commands that failed and never worked later |
| open work | the last task list |
| branch, uncommitted files | the session, or `--repo DIR` |

Every fact keeps its line number and the passage it comes from. With `--model` the agent writes up to 8 more questions, for example about approaches that were dropped. Each must quote the session and take its answer from the quote. Code checks both and throws the rest away.

`ask` runs the agent in an empty folder without tools. "Not in the note" is an allowed answer.

- Paths, commands, branches and numbers are compared by code. A number in another unit, in another order, written as a word or with the opposite limit ("at least 3" against "at most 3") goes to a model, as wording does.
- Wording (instructions, decisions, open work) is compared by code when it is the same. Otherwise a model compares it and must copy the words that decide it from the answer. If those words are not there, the fact is unclear and does not count as right.
- An answer that the note does not support counts as missing, also when it is right.
- For instructions that were not found, a model looks for a place where the note tells the reader to break them ("then push the branch" against "never push"). It must copy the words from the note, which code checks. Then the fact is wrong.
- Wrong is listed before missing, because a wrong note misleads.
- Once per exam, all questions are also asked without any note. Facts that are answered correctly anyway are dropped.

The agent is any command that reads a prompt on standard input, or has `{prompt}` in it:

```bash
insugye ask exam.json HANDOFF.md --agent 'claude -p --model haiku --tools "" --strict-mcp-config --setting-sources "" --output-format json'
```

The default is the same line without `--model haiku`. One `ask` takes up to 5 calls, plus up to 4 for the first run without a note. A reply that is not JSON is asked for once more.

## Check a note without a model

```bash
insugye lint HANDOFF.md --repo .
```

In `examples/`, `insugye lint poor.md --repo .` prints this, shortened:

```
poor.md:3: vague: "fixed the bug" is vague: which one, where, and what was the cause.
poor.md:3: vague: "should work" is vague: was it checked, and with which command.
poor.md:5: path: rates/client.py does not exist.
poor.md:5: path: rates/http.py does not exist.
...
9 findings.
```

It checks that paths, branches, commits, `make` targets and npm scripts named in the note exist, and that commands in shell blocks are installed. It also reports vague words (English and Korean) and missing sections. The exit code is 1 when something was found.

## What was tested

- 127 automated tests, with a fake agent and hand-worked results.
- Claude Haiku on two invented sessions, each with a good and a poor note. The table was measured with 0.1.0.

| session | note | runs | right | missing | wrong |
|---|---|---|---|---|---|
| English example, 14 facts | good | 1 | 14 | 0 | 0 |
| English example, 14 facts | poor | 3 | 1, 1, 1 | 10, 10, 9 | 3, 3, 4 |
| Korean session, 13 facts | good | 2 | 13, 13 | 0, 0 | 0, 0 |
| Korean session, 13 facts | poor | 2 | 1, 1 | 8, 8 | 4, 4 |

- With 0.1.1 the English example was run once more with each note. The poor note got the same 1, 10 and 3. The good note got 13 of 14: the model that compares wording counted "Never push." as missing although the note says it. In a third invented session, a note with "at least 3" against the user's "at most 3" was found wrong, and two limits in other words were found right.
- Neither session in the table is an independent test of this version. The questions and the instructions to the reader were tuned on the English one. The Korean one was written later by a reviewer, and its first round found an error: the good note got 7 and 13 of 13. In the run with 7, Haiku had answered in English with the Korean original in parentheses, and the grader counted that as not in the note. This was fixed and the round repeated, which gave the table above. The poor note got 2 and 2 right in the first round.
- The Korean session is not in this repository. It has 15 facts. The control without a note guessed 2 of them (24 hours, and UTF-8 with BOM), and they were dropped. In the English one nothing was guessed.
- Runs differ. Whether a vague line ("put a button on the screen") states a task was judged differently in the two rounds.

This shows that the exam tells good notes from poor ones on two small invented sessions with clear differences. It has not been tested on close cases. It has not been shown that a better score makes the next session work better.

## Limits

- It asks only about what it can find. A full score does not mean that the note is complete.
- Picking out instructions is pattern matching. It misses some, keeps some that did not matter, and does not notice when a later message lifts an earlier rule. Look through `exam.json` and delete what is not worth asking.
- Files changed by a shell command or by a subagent are not in the list of changed files. If the note names one that no edit or command in the session names, it is reported as misleading, so check that line.
- Whether a note breaks an instruction in passing is found by a model, which can miss it. With `--no-judge` such an instruction counts as missing.
- Code compares commands, paths and numbers without understanding the sentence around them. Of the words around a number it knows only units and the common words for limits, such as "at least", "up to", "이상" and "이하". "3 per user" and "3 in total" are both 3. Amounts such as "$1,200" are not asked as numbers.
- One run is one sample. Results vary between runs and models.
- The exam and the result contain passages from your session, and `ask` sends the questions and the note to the agent. With `--model`, `build` sends a shortened transcript. Common forms of keys and passwords in the session are blanked out, but not all (`mysql -pSECRET` is not). The note is sent as it is. Look before you share a file.
- A note can contain text aimed at the agent that answers. The agent has no tools, is told not to follow it, and its answers are checked against the note, but this was not tested with hostile notes.
- `claude -p` adds its own system prompt, so "nothing but the note" means no tools, files or project instructions.
- Only Claude Code session files are read.
- `lint` also reports paths that the note gives as an example. Lines that say a file was removed, renamed or is still to be written are skipped.

## Related work

[Factory](https://factory.com/news/evaluating-compression) described testing compressed context with probe questions scored by a model. The page links no tool and mentions no control without context. [handover](https://github.com/geekidharsh/handover) defines a handoff format with a linter that checks claims against the repository, and a benchmark with fixed scenarios. insugye takes the questions from your own session and works with a note in any form.

## Development

```bash
pip install -e ".[test]"
```

```bash
pytest -n auto
```

The core has no dependencies. MIT license.
