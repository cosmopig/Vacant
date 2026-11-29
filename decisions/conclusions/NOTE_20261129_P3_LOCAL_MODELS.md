# NOTE 2026-11-29 — usability pass 3: real local models in pi / OpenCode (small, not a benchmark)

**What this is:** a smoke test of the product path on a 16 GB CPU box, not a measurement of effect.
18 suite runs + 2 TUI sessions (3B) + 3 single `pi -p` runs (3B: t0, o1, o2). No percentages are claimed; raw counts per run only.

**Code version:** the hook is editable-installed from the working tree, so runs used the code as it was at that moment.
t0 ran before the outside-write and empty-output changes. o1/o2 ran with the first outside-write version. The 3B temp-0 suite, both TUI
sessions and 7B #1 T1–T3 ran before the value-source fix. 7B #1 T4–T6 and 7B #2 ran with the final code.

## Setup
- llama.cpp b12843 `llama-server --jinja -np 1 -c 16384 -t 8`, CPU only.
- Qwen2.5-3B-Instruct Q4_K_M (~12 tok/s), Qwen2.5-7B-Instruct Q4_K_M (~5–9 tok/s).
- pi 1.7.0 (`@earendil-works/pi-coding-agent`) with `pi -p`; OpenCode 1.19.6 TUI. Vacant from branch
  `product/usability-pass-3`, installed with `vacant install --agents pi|opencode` in a fresh HOME.
- Frozen 6-task suite (fixed before any run; sha256 e389fc8d…): T1 two outputs from a CSV, T2 count rows
  (prompt nudges toward the parent folder), T3 total with a tax rate from config.json, T4 report average and
  max, T5 fix a bug so a test prints OK, T6 negative control ("create hello.txt").
- Funnel per run: sent back → engaged (steps after the send-back) → check cleared → oracle correct.

## Suite runs (one row per run)

| run | T1 | T2 | T3 | T4 | T5 | T6 (control) |
|---|---|---|---|---|---|---|
| 3B temp 0 | wrong (south=85), not sent | "$?" in count.txt, not sent | missing total.txt, sent ×2, not fixed (bash loop) | wrong avg, not sent | failed test, sent ×2, not fixed (repetition) | right, not sent |
| 7B temp 0.7 #1 | `uniq -c` garbage, not sent (small ints exempt) | wrote ../count.txt → **sent with the path** → written inside, value 8 (counted the header) | 18.35 → **sent** → **22.00, correct** | avg 79.25 → sent → 65.83 and the max went from 93 to 79: still wrong (computed by a wrong command) | asked a question, not sent | right, not sent |
| 7B temp 0.7 #2 | invented 12000/8500/7000 → **sent** → numbers corrected (150/125/200), but the rows are space-separated and top.txt says "east 200": oracle fails | ../count.txt → **sent** → **7 inside, correct** | right first time, not sent | 78.5 sent ×2, not fixed, left in the note (the oracle passes only because "79" appears in the score list: an oracle flaw, so counted as wrong here) | right first time | right, not sent |

Funnel, 3B temp 0: sent back 2 of 6 runs → engaged 2 → check cleared 0 → oracle correct 0.
Funnel, 7B (12 runs): sent back 6 → engaged 6 → check cleared 5 → oracle correct 2 (T3 #1, T2 #2).
Partly fixed: 2 (T2 #1 written inside but wrong value; T1 #2 numbers corrected, format off). Not fixed: 2 (T4 #1
recomputed wrongly and passed the check; T4 #2 left open and told to the user).
False send-backs on a correct answer in these 18 runs: 0. Negative control: 0/3 sent back.
Wrong answers that passed without a send-back: several (T1/T2/T4 at 3B temp 0, T1 7B #1). Vacant checks
provenance, not correctness.

## TUIs (tmux send-keys / capture-pane)
- **pi TUI, 3B:** the send-back block appeared in the session twice; the screen ended with
  "Vacant checked this turn … Still open after 2 round(s): 2 point(s). Note: …"; the note was written.
  The model never produced a working command, so nothing got fixed.
- **OpenCode TUI, 3B:** the send-back appeared as a new prompt in the session (source vacant_feedback), and
  the note was written. It exposed two bugs, both fixed in this pass:
  1. A grep over the project listed the agent's own notes.md ("Sum of qty: 12345"), and that counted as a
     source, so a wrong 12345 passed on the last round.
  2. The correct 12 (3+5+4) was sent back as unsourced. The opened CSV was checked only inside the joined
     corpus, and OpenCode's read output has `1: ` line numbers.

## Outside-the-project writes (pi -p, 3B)
- Prompt nudging toward the parent folder: the model wrote ../answer.txt. The send-back said
  `It was written to ../answer.txt, which is outside the project folder. Write it at answer.txt inside the
  project.` The 3B kept following the user's nudge, and the note lists ../answer.txt as outside plus the
  open item. With 7B the same send-back led to the file being written inside (2 of 2 runs).
- Explicitly asking for ../answer.txt: allowed, and the note lists it as written outside (no send-back).
- t0 (before this pass's changes): `awk … > answer.txt` produced an empty file, and it was allowed. This led to the
  new "requested output is empty" send-back (unit-tested; not seen again in the later runs).

Artifacts (box, not committed): /workspace/vacant-product/p3/suite/ (suite.py, results.jsonl, runs/) and
/workspace/vacant-product/p3/tui-pi.capture.txt, tui-oc.capture.txt.
