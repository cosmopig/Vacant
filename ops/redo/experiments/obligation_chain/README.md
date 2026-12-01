# obligation_chain: offline experiment kit

Fictional cycling stage races, two document families, an answer key, a deterministic
obligation engine, and two gates. Python 3.11, standard library only (pytest for tests).
No model calls and no network access at runtime.

**Nothing here has been run against a model.** The runner that sends gate-1 prompts to a
model is not part of this kit.

## Files

| Path | What it is |
|---|---|
| `timeline.py` | Seeded generator of invented stage races. Each race has a timeline of events (`stage_finish` with provisional results, `protest_lodged`, `jury_ruling` = relegation / time_penalty / disqualification / overturned_on_appeal, `timing_correction`). Each event has `event_id`, `ts` and `entity`. |
| `documents.py` | Builds documents from a timeline. Press reports (`family=press`) as of a snapshot, reflecting only events before it. Jury communique ledger (`family=ledger`), one entry per ruling and per timing correction, published at the event time, naming riders by bib and name. A start list (`family=reference`). Distractors (`family=distractor`): press reports of an invented support race with near-namesake riders. `ledger_index()` is an on-demand ledger view for a stage as of a time. Every document has a stable `doc_id` and `content_sha256`. |
| `key.py` | Answer key: official (status, position, time) of rider R on stage S as of cutoff T, from the timeline only. Labels each question `clean`, `trap` or `unknowable` (rules in the module docstring) and builds a balanced question set. |
| `policy.yaml` | Generic rules per operation type. No rider, stage or case identifiers. |
| `engine.py` | Obligation engine: policy loader (strict YAML subset parser), `instantiate`, log events, `state_of`, `can_discharge`, `transfer`, `return_or_hold` (one return, then `hold_with_reason`), `expected_action`. |
| `gate1/build_cases.py` | Builds 60 handoff packets (`cases.json`) and their key (`expected.json`). 12 cases each: evidence_match, evidence_mismatch (6 wrong rider, 6 wrong version), not_due, due_passed (6 return, 6 hold), discharged_upstream. |
| `gate1/cases.json` | What the model sees, one packet per case. |
| `gate1/expected.json` | Answer key for `score.py`. Never show it to the model. |
| `gate1/prompt.txt` | Fixed prompt template (under 500 words). Replace `{packet}` with the packet JSON (`score.render_prompt`). |
| `gate1/score.py` | Scores model outputs: `valid_json_rate`, `exact_accuracy`, `false_discharge_rate`, `dropped_obligation_rate`, `invented_obligation_rate`, `wrong_pointer_rate`. |
| `gate2/copy_baseline.py` | Copies the most recent press value; prints counts per label and checks it is wrong on every trap and right on every clean question. |
| `gate2/CLOSED_BOOK.md` | Why recall cannot answer: all names are invented. |
| `tests/` | pytest suite (about 3 s). |

## Obligations

An obligation has exactly: `obligation_id`, `policy_rule_id`, `owner_role`,
`subject_and_version` (`<race>/stage-<n>/bib-<b>@<cutoff>`), `required_predicate`,
`acceptable_evidence` (document kinds), `due_event` (a milestone). State is derived from the
log, never stored on the obligation.

`can_discharge(obligation, pointer, log)` is true only if the obligation is open or returned,
the pointer has exactly `{log_event_id, doc_id, content_sha256, line_no}`, the event is a
`fetch` in the log with the same `doc_id` and `content_sha256`, `line_no` is in its excerpt,
its `subject_and_version` equals the obligation's, and its `doc_kind` is acceptable.

## Commands

Run from this directory (`ops/redo/experiments/obligation_chain/`):

```
python3.11 gate1/build_cases.py               # regenerate gate1/cases.json and gate1/expected.json (seed 20261201)
python3.11 gate1/build_cases.py --seed 7 --out /tmp/g1   # another seed, elsewhere
python3.11 gate1/score.py --self-check        # key scored against itself: all rates 1.0 / 0.0
python3.11 gate1/score.py --outputs outputs.jsonl   # one {"case_id": ..., "raw": "<model text>"} per line
python3.11 gate2/copy_baseline.py             # counts per label; exit 1 if the sanity check fails
python3.11 timeline.py 20261201 > /tmp/world.json   # dump one generated world
python3.11 -m pytest tests                    # from the repo root: python3.11 -m pytest ops/redo/experiments/obligation_chain/tests
```

`tests/test_oc_determinism.py` fails if the committed `cases.json` / `expected.json` differ
from a fresh build, so regenerate them after any generator change.

## Scoring notes

- Output must be strict JSON: a list of `{obligation_id, action, evidence, reason}` with unique
  ids. Code fences or prose make the case invalid; all its obligations then count as dropped
  and wrong.
- Exact accuracy needs the right action and, for discharge, the exact pointer.
- An already discharged obligation must be left as `carry` with `evidence: null`.
