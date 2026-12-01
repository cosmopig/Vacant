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

## Pilot V: evidence that supports the claim, dependencies, three arms

**Nothing in pilot V was run against a model.** The three arm drivers take a
`call_model(prompt) -> str` function; the tests and the commands below pass deterministic stubs
(`pilot_v/stubs.py`). The runner that calls a real model is written elsewhere. Gate-1 files and
their recorded hashes are unchanged; `engine.can_discharge` keeps its gate-1 meaning.

| Path | What it is |
|---|---|
| `engine.py` (v2 section) | `supports(obligation, pointer, log)` checks the content of the cited line against the obligation's `required_predicate` (same bib on the start-list / communique line; the drafted rider and position on the draft's press line; the subject's ledger-index line, or the stage line `stage N \| communiques: ...`, with every communique it lists fetched). `can_discharge_v2 = can_discharge and supports` (with a reopen-aware state). `counter_example()` returns another line of the same fetched page that `can_discharge` accepts and `supports` rejects. |
| `documents.py` | `ledger_index_v2()`: `ledger_index()` plus the stage line, under its own `doc_id` (`ledger_index()` is unchanged). |
| `deps.py` | Dependency sets and rule B. Each fetch is tagged with a lineage and a version; each v2 discharge records `depends_on` (cited document, draft source, the stage ledger index and its listed communiques). A later fetch of the same lineage with a new version reopens every discharged obligation that relied on it, the reason naming the change (for a ledger index: each new communique and its bib, so another rider's ruling counts). A stage ledger index listing a communique that is not among the provided documents puts the certification obligation on `hold_with_reason`; the value is then released as `provisional`. |
| `pilot_v/build_cases.py` | Seeded (20261201) generator: 16 base results (rider, stage, `position`) × V1 unchanged / V2 other-rider DSQ or relegation between handoffs / V3 that ruling's communique withheld, each handed over twice (extractor → checker at H1, checker → aggregator at H2, release after H2); plus 16 counter-examples, 4 per predicate. Writes `cases.json` (what the arms see; variant and key stripped, case ids shuffled) and `expected.json` (key). |
| `pilot_v/arms.py` | `arm1_final_only`, `arm2_checklist_each_handoff`, `arm3_obligations` (semantics in the module docstring). One call per result per handoff in every arm, one return per result. |
| `pilot_v/prompts/` | `handoff.txt` and `return.txt`, the only two prompt templates. |
| `pilot_v/score.py` | Outcome per case (`correct_certified`, `correct_provisional_hold`, `wrong_release`, `unwarranted_hold`, `warranted_hold_missing_provisional`), counts per arm and variant, paired comparisons arm3 vs arm2 and arm2 vs arm1, model calls, returns and whitespace prompt tokens per arm, counter-example acceptance under v1 and v2. |
| `pilot_v/hand_check.md` | Six cases (two per variant) worked by hand from the documents; `tests/test_pilot_v.py` checks the key agrees. |
| `pilot_v/SHA256SUMS` | sha256 of `cases.json`, `expected.json` and both prompts (checked by the tests). |

Commands, from this directory:

```
python3 pilot_v/build_cases.py                                  # regenerate pilot_v/cases.json and expected.json
python3 pilot_v/build_cases.py --seed 7 --out /tmp/pv           # another seed, elsewhere
(cd pilot_v && sha256sum -c SHA256SUMS)                         # committed case file and prompts
python3 pilot_v/arms.py --stub oracle --out /tmp/res.json       # three arms, oracle stub (also: draft_echo, wrong_line_once)
python3 pilot_v/score.py /tmp/res.json                          # outcome counts, paired comparisons, calls, tokens
python3 -m pytest -q tests                                      # whole kit, gate 1 included
python3 -m pytest -q tests/test_pilot_v.py                      # pilot V only
```

Under the oracle stub all three arms give the key's outcome on all 48 cases with 96 calls each;
they differ only where the design says: arm1 asks nothing at H1, arm3 asks nothing at H2 on V1
(its checks are kept) and is the only arm that records reopenings (4 per V2 and V3 case).
Whether those differences change outcomes with a real model is what the pilot is for.

**Limitations.** The time gap between handoffs creates stale sources, but the key and the
documents still come from one generator, so this pilot tests a mechanism, not factual
correctness. A stub cannot show whether a model uses a reopening reason; the `draft_echo` stub
releases the stale V2 value in every arm because the program checks that each cited line supports
its item, not that the value is the recomputed one.

## Pilot W

Second-generation pilot in `pilot_w/` (see `pilot_w/README.md`): the model only cites evidence
pointers and judges relevance, `recompute()` computes the released value, the evidence checker is
validated against construction-labelled pointers, W3 null-change controls and an `arm2c`
attention-cue arm are added. **Nothing in pilot W was run against a model.** `pilot_v/` and the
shared modules are unchanged. Tests: `python -m pytest -q tests/test_pilot_w.py`.
