# Pilot W: model cites, program computes; validated checker; null controls; attention-cue arm

**Nothing in pilot W was run against a model.** Every arm takes an injectable
`call_model(prompt) -> str`; all commands and tests use the deterministic stubs in `pw_stubs.py`.
`pilot_v/` is not modified (its files and `SHA256SUMS` are frozen) and no shared module
(`engine.py`, `deps.py`, `key.py`, `documents.py`, `timeline.py`) was changed: everything new is in
`pilot_w/` and reuses the shared modules by import. Standard library only; tests use pytest.

| Path | What it is |
|---|---|
| `pw_build.py` | Seeded (20261201) generator. 20 base results, each on its own stage (no ruling document is shared by two base results) x W1 unchanged / W2 affects (8 x -1, 6 x -2 from two rulings, 6 x +k when the target is relegated) / W3 null (a ruling about a rider behind the target, or a time penalty that leaves a rider ahead) / W4 missing ruling (communique withheld, index lists it). Writes `cases.json` and `expected.json`; every case is asserted against the timeline key and against `recompute`. |
| `pw_checker.py` | `recompute(result, cited_rulings, documents)` (the released value, from cited ledger lines only), `supports_v3` (v2 plus race/stage of the cited document, latest index version, `ruling_accounted` for communique Decision lines incl. appeals), `can_discharge_v3`, `discharge_v3` (records the relevance judgement), `depends_on_w`, per-entry `W-RULING-ACCOUNTED@<doc>` obligations. |
| `policy_w.yaml` | The four pilot-V rules plus `W-RULING-ACCOUNTED`. |
| `pw_arms.py`, `prompts/` | `arm1_final_only`, `arm2_checklist_each_handoff`, `arm2c` (arm2 + the line `new ledger entries since last handoff: <doc ids>`), `arm3_obligations` (persistent per-result obligations; reopened when a dependency version changes, with the same line as reason). One call per result per handoff, at most one return per result. The reply has only pointers and `affects_this_result / does_not_affect / cannot_tell`; any `value` in it is ignored. Every call's prompt size and sha256 is recorded. |
| `pw_stubs.py` | `oracle`, `cue_means_change`, `never_changes`, `random_pointer`. |
| `pw_score.py` | Pilot-V outcome classes plus `changed_when_should_not` (W3); primary table per arm x variant; paired helper by base result and by ruling cluster (exact McNemar); prompt-size summary. |
| `run_stubs.py` | Writes `reports/stub_tables.{md,json}` and checks the acceptance conditions. |
| `hand_check.md` | Eight worked cases (two per variant); a test compares them with the key. |
| `checker_validation/` | `build_set.py` + `LABELLING.md` (gold labels by construction, never by calling a checker), `labelled_pointers.json`, `validate.py` -> `confusion.{md,json}` (supports_v3 and v2), `replay_pilot_v.py` -> `replay/` (pilot-V pointers accepted by gate 1 and rejected by v2, by reason and batch, plus a seeded 60-item sample for human labelling; does not read `pilot_v/expected.json`). |
| `hashes.py`, `SHA256SUMS` | sha256 of the generated case files, prompts, policy and labelled set. |

## Commands (from `ops/redo/experiments/obligation_chain/`)

```
python pilot_w/pw_build.py                              # cases.json, expected.json
python pilot_w/checker_validation/build_set.py          # labelled_pointers.json
python pilot_w/hashes.py                                # SHA256SUMS (--check to verify)
python pilot_w/checker_validation/validate.py           # confusion.md / .json
python pilot_w/checker_validation/replay_pilot_v.py     # replay/replay_counts.*, replay_sample.jsonl
python pilot_w/run_stubs.py                             # reports/stub_tables.md / .json
python -m pytest -q tests/test_pilot_w.py               # about 5 s
```

## Acceptance of the design (stubs only)

The design is acceptable only if `cue_means_change` does not win on W2+W3 combined and
`never_changes` gives the same table in every arm; both are asserted in `tests/test_pilot_w.py`
and printed at the end of `reports/stub_tables.md`.

## Limitations

- Documents and key still come from one generator (`timeline.py` / `documents.py` / `pw_build.py`);
  the checker's gold labels are derived from the same generator's layout. This tests a
  mechanism, not factual correctness.
- `recompute` trusts the relevance judgement: a ruling cited as affecting the result moves the
  target by the fixed rule in its docstring. A model that says "affects" for a null ruling gets a
  wrong value, which is what W3 measures; it is not caught by the checker.
- W4 is decided by the program (an index entry whose communique is not provided cannot be
  discharged), so every arm and stub holds W4 provisionally; W4 measures nothing about the model.
- Stubs read the prompt; they show what the scoring can discriminate, not how a model behaves.
