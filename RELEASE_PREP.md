# Vacant 0.9.2 Release Prep (`release/0.9.2-prep`)

> **使用者 11/25 決定不發 0.9.2，下一個發布是 1.0.0。** 這個分支與 rc6-final（`b1ca9b1ff`）留著當之後的基礎；不重建 wheel、不推 main、不上 PyPI。 (User decision 2026-11-25: 0.9.2 will not be published; the next release is 1.0.0. This branch and rc6-final stay as the base for later work; no wheel rebuild, no push to main, no PyPI.)

> **2026-11-30 更新：使用者改為把 0.9.2（本分支，產品碼＝rc6-final `b1ca9b1ff`）合併進 `main`；不建 GitHub Release、不上 PyPI（PyPI 仍是 0.9.1）。上面 11/25 的那一行保留作為紀錄。** (Update 2026-11-30: the owner decided to merge 0.9.2 into `main`; no GitHub Release and no PyPI upload.)

> **2026-11-30 再更新：使用者指示 0.9.2 上 PyPI。** 以 GitHub Release `v0.9.2`（tag 在 `main`）觸發 `publish.yml`（Trusted Publishing）。發出去的是 `main` 當時的內容，比 rc6-final 多了 PR #119 為 CI 通過所做的修改（README 首屏、型別註記、node --test spec 輸出的失敗名稱、安全掃描具名例外、recorder 追加時只讀最後一個位元組）。 (Update: the owner asked to publish 0.9.2 to PyPI via GitHub Release v0.9.2.)

Prepared from `origin/main` (`c097899e7`, 0.9.1) by cherry-picking product code, tests, and user docs from `redo/rc2` (`a92adc2a8`, 0.9.2), then rc3.1 (`5d8892020`: the agent's copy reaches the project's `node_modules` via a symlink so it can run `npm test`) and rc4 (`652c50d36`: that `node_modules` is read-only during attempts and checks, and any change stops the run), and finally **rc5**. rc5 came out of five rounds of adversarial review by Devin, with fixes by agy and review by Claude. It was first frozen at `redo/rc5` `83e84da29`, then reopened twice for the independent verification's P1/P5 and N1/N2. **Final: `redo/rc5` tag `rc5-final` = `1d764cc69`, which contains the last product change: the closing fix after the third verification. In this branch, rc5 is merged at `757ade62f`. Then rc6 (messages, output, interrupt handling and README only; the delivery policy is unchanged) was ported from `redo/rc6` and finalised after two more independent verifications: the artifact under review is built at `b1ca9b1ff`.** See `docs/RC5_CHANGES_VS_RC4.md` (rc6 sections) and `docs/KNOWN_LIMITS_0.9.2.md`. Not pushed, not published.

## 0. Read first: what the human is asked to approve

1. **The README first screen is applied, and it contains efficacy sentences.** `README.md`, `README.en.md` and
   `README.ja.md` were changed in `f1f5ac440`, `991feb71a` and `9d8a4a3c5`; the proposal file was removed. The new
   first screen describes `vacant do <agent>` (the restart mode) and states measured results with their conditions:
   - a single sentence merging the confirm1 (1003) and confirm1c (1004) pre-registered EFFECTIVE sentences, word for
     word except that the machine bracket covers both batches; each batch's verbatim sentence is linked;
   - a table of the three batches closed on 2026-11-21. unused40 shows a difference, with its conditions stated
     next to it. hardpy26 and W3-5 Python show no difference measured. Costs, the full W3-5 denominator and the
     overlap between the task pools are stated too;
   - a known limit: each attempt is capped at 600 s by default;
   - (rc5) the receipt caveat next to "signed into an offline-verifiable record": it protects against tampering after the fact, not against forgery by a same-user program, including the agent. Also the "kept fixed / inputs not fully traced" wording, the agent's own `node_modules` copy, and a link to `docs/KNOWN_LIMITS_0.9.2.md`.
   The linked conclusion files and REPORTs were brought into this branch (`decisions/conclusions/` ×5 and
   `ops/redo/results/` ×12), so no link is broken. **This wording is what needs the human's approval before it
   reaches `main`.**
2. **The one artifact to review (rc6 final):** `~/dev/ops/release_0.9.2/b1ca9b1ff/vacant_network-0.9.2-py3-none-any.whl`,
   SHA256 `a575c66106a45dc13a1546cf0b4cd5aa35948935ffef607e0111746f2f83dcbb` (see §2). Built from `release/0.9.2-prep` at `b1ca9b1ff`.
   - **What it changes relative to rc5-final** (`1d764cc69` / `757ade62f`, wheel `5bbc57af…`): messages, output, Ctrl-C/SIGTERM handling, `vacant demo gate` honouring `VACANT_HOME`, `vacant audit show` per-attempt detail, and one retention fix (gc keeps the backups of a run killed during write-back for 7 days). Seven product files differ (§4). The delivery policy (which attempt is chosen, what is written back, attempts and time limits, how acceptance runs, the conditions for exit 0/40/43) is unchanged.
   - **Evidence of policy equivalence:** `tests/adversarial_rc5_repro/POLICY_DIFF_RC6_RESULT.md` — both versions installed from their wheels: 13/13 original scenarios identical, the baseline-already-passing scenario identical except its headline, and Ctrl-C different as intended (receipt, message, project unchanged). Two independent verifications (Opus sub-agent) found no departure from rc5-final's delivery policy. Details: `docs/RC5_CHANGES_VS_RC4.md`, sections "rc6 相對 rc5-final", "審查後的補充", "第二次查證後的修正".
   - ⚠ **What the running experiments measure:** confirm3, E4B (closed: EFFECTIVE) and the W3-5 JS rerun on Colab, and atimeout / confirm2oc queued on the local machines, are bound to **rc5-final** (`5bbc57af…`), not to this artifact; rc6 differs from it only as above. confirm2 (1004) measures `37005ec2…` (rc4 code); see `docs/RC5_CHANGES_VS_RC4.md`.
3. **Not done and not approved:** pushing this branch, merging to `main`, publishing to PyPI.
   - The branch's upstream (which pointed at `origin/main`) has been unset, so a bare `git push` fails.
   - The active pre-push hook (`.beads/hooks/pre-push`, through `core.hooksPath`) rejects every ref except
     `auto/*`. Simulated: `main` exit 1, and `release/0.9.2-prep` exit 1 too. Pushing this branch for review
     will need that hook to allow it, which is the human's call.

## 1. Test Verification

Command run with `/home/user1/dev/Vacant/.venv/bin/python`:

```bash
PYTHONPATH=. /home/user1/dev/Vacant/.venv/bin/python -m pytest -q tests/
```

*(Note: `pyproject.toml` sets `addopts = "-q --ignore=tests/fixtures"`, so passing `-q` invokes `-qq` and suppresses pytest's final footer line. Outcomes below are tallied directly from the full run output.)*

- **All 59 added/modified 0.9.2 product test files** (`tests/` diff minus `tests/fixtures/`): **1171 passed, 1 skipped, 0 failed** (exit 0; run at `6c41cd6fc`, product code unchanged since).
- **Full `tests/` suite, rerun at `757ade62f` (rc5 final, after the third verification's closing fix)** (4756 tests): **4687 passed, 68 skipped, 1 failed** (exit 1, 924 s). Earlier runs: `dc85880ba` 4684 passed; `ea46c8a47` 4664 passed; `d86ef906a` 4650 passed. The same single pre-existing failure appears every time.
  1. `tests/test_twin_vm_retention.py::test_loop_refuses_enclosure_with_store_inside_repo` — a pre-existing `ops/exhibit/twin/twin_loop.sh` test. In a fresh git worktree, `ops/exhibit/twin/store/` does not exist before line 144 (`cd "$(dirname "$DB")" 2>/dev/null && pwd`), so the repo-enclosure guard sees an empty string and skips exit 2. The `ops/exhibit/twin/store/` that the test created (gitignored) was removed afterwards.

**Excluded test function in included test file:**
- `tests/test_adapters_restart.py::test_policy_matches_the_harness_policy` was removed because it dynamically loads `ops/redo/redo.py` (excluded from this release branch). The other 14 unit/security/CLI tests in `tests/test_adapters_restart.py` remain and pass.

## 2. Wheel Build & Fresh-Venv Smoke Check

**The artifact to review, and to publish after approval (rc6 final):** `~/dev/ops/release_0.9.2/b1ca9b1ff/vacant_network-0.9.2-py3-none-any.whl`
- SHA256: `a575c66106a45dc13a1546cf0b4cd5aa35948935ffef607e0111746f2f83dcbb` (in `SHA256SUMS` next to it; directory read-only; `SOURCE` records the commit `b1ca9b1ff`).
- Built from a clean `git archive` of `release/0.9.2-prep` at `b1ca9b1ff`. 125 entries, the same set as rc5-final's wheel; 0 `reqloop`; METADATA is this branch's `README.md`. Product code is byte-identical to `redo/rc6` HEAD; it differs from rc5-final in seven files (§4).
- rc6 checks with this wheel (installed in a fresh venv, `~/dev/ops/rc6rel_venv`): policy differential against the rc5-final wheel 13/13 + 1 + 1 (above); interrupt tests (`tests/test_restart_rc6_interrupt.py`, `test_restart_rc6_signal_window.py` with `VACANT_TEST_BIN`) pass 3/3 runs; a single-SIGINT sweep over 127 start offsets (20–398 ms) gave 64 delivered, 47 clean interrupts (exit 130, project unchanged, receipt) and 16 interrupts while Python was still importing modules (traceback, exit −2, nothing run; KNOWN_LIMITS 20), with no uncaught interrupt and no misreported project state.
- Full `tests/` suite at `b1ca9b1ff` (the commit the wheel is built from): **4712 passed, 67 skipped, 1 failed** — the same single pre-existing failure as below (`test_twin_vm_retention.py::test_loop_refuses_enclosure_with_store_inside_repo`; the `store/` it created was removed). At the port (`0c98f3bc2`) the suite was run with a before/after listing of the real `~/.vacant*` state directories: no write from the tests (test isolation in `tests/conftest.py`).

**Previous artifact (rc5 final), superseded by the file above:** `~/dev/ops/release_0.9.2/757ade62f/vacant_network-0.9.2-py3-none-any.whl`, SHA256 `5bbc57afda540466b8dde88dba5f225b00a52185045541b79f8cb54c79888899`. The experiments launched since 11/22 are bound to it (confirm2 is bound to `37005ec2`, below). The rc5 smoke checks below were run with it.
- Extra smoke with this wheel:
  - non-package `tests/` with a kept-fixed `tests/expected.py` and a same-named root `expected.py`; the agent changes only the root one ⇒ 3× FAIL, exit 40, the test dir resolves first;
  - `src/` layout without PYTHONPATH ⇒ not accepted, and the message prints `tests could not be loaded: ModuleNotFoundError: No module named 'pkg'`.
- Extra smoke with this wheel for N1: tests in a `tests/` package import a root module, and the agent fixes it ⇒ baseline FAIL, attempt 1 PASS, exit 0, `kept fixed: tests/__init__.py, tests/test_mycal.py`.
- Earlier smoke for P1, with the refrozen wheel `ea46c8a47`, using the verification's repros:
  - project `queue.py` fixed by the agent ⇒ baseline FAIL, attempt 1 PASS, exit 0;
  - project `statistics.py` broken by the agent ⇒ 3× FAIL, exit 40.
- 125 entries; 0 `reqloop`, 0 `ops/`, 0 `tests/`.
- Fresh venv: `vacant --version` → `vacant 0.9.2`; `vacant do --help` → exit 0.
- End-to-end smoke with this wheel. Scripted agent fixing `calc.add` on a unittest project:
  - baseline FAIL → attempt 1 PASS → delivered, exit 0;
  - message: `kept fixed …: test_calc.py`, `changed files: ~calc.py`;
  - `vacant audit list --strict`: the record is signed and verified, integrity `traced`, exit 0.
- rc5 hardening evidence:
  - `tests/adversarial_rc5_repro/` holds the five review rounds' reports and repro scripts;
  - `tests/test_restart_rc5*.py` holds 150 regression tests;
  - the policy differential `tests/adversarial_rc5_repro/policy_diff_rc4_rc5.py` gives 10/10 identical, plus 3/3 expected differences (the P1 and N1 fixes) judged correctly.

**Earlier candidates.** Each has its own read-only directory and none is overwritten. They are superseded: only the file above is up for review.
- `~/dev/ops/release_0.9.2/dc85880ba/`: SHA256 `f73432dc…`. This is rc5 with N1/N2, superseded by the closing fix (non-package test-dir import order).
- `~/dev/ops/release_0.9.2/ea46c8a47/`: SHA256 `5a3f20c3…`. This is rc5 after the P1/P5 refreeze, superseded by the N1/N2 final.
- `~/dev/ops/release_0.9.2/d86ef906a/`: SHA256 `f0c44904…`. This is rc5 at its first freeze (`83e84da29`), superseded by the P1/P5 refreeze.
- `~/dev/ops/release_0.9.2/2c9791759/`: SHA256 `37005ec2aa91af874f6697d7ea55434ba6889c5e116ad9de05eb06aca7d4ac2c`. This is rc4 code, built before the README was applied. **confirm2 (on 1004) is bound to it**, and confirm2c (Colab, closed) measured it. The experiments launched since 11/22 (confirm3, E4B, the W3-5 JS rerun, and atimeout and confirm2oc queued on 1003/1004) are bound to rc5-final `5bbc57af…` (§0.2).
- `~/dev/ops/release_0.9.2/f1f5ac440/` (`a4ce0661…`) and `~/dev/ops/release_0.9.2/9d8a4a3c5/` (`a9a54d0c…`): rc4 code with the README edits. Each differs from `37005ec2` only in METADATA and RECORD.
- rc3: `~/dev/ops/rc3_dist`; rc4: `~/dev/ops/rc4_dist`.

## 3. Diff Summary vs `origin/main` (`c097899e7`)

### Included (97 files changed/added + this `RELEASE_PREP.md`)
- **`vacant_network/`** (+3 added, ~25 modified; 28 files):
  - Added: `adapters/restart.py`, `audit_export.py`, `retention.py`
  - Modified: `__init__.py` (`0.9.1` → `0.9.2`), `cli.py`, `mcp_server.py`, `statusboard.py`, `adapters/{cli,hook,hookpolicy,mode,run}.py`, `intake/{cli,verifiers}.py`, `trace/{blame,budget,cli,evidence,feedback,recorder,review,stopcheck,workspace,zerostop}.py`, `vrun/{acceptance,gateshim,launcher,retry}.py`.
  - Verified with `grep -rn 'reqloop' vacant_network/`: zero imports of `reqloop` (only a docstring note at `vacant_network/adapters/run.py:181` stating it does not import `reqloop`).
- **`docs/`** (+3 added, ~1 modified; 4 files):
  - Added: `docs/AUDIT_RECORD_V1.md`, `docs/RETENTION.md`, `docs/UNIVERSAL_TASKS.md` (referenced by `trace/evidence.py` and `trace/zerostop.py`).
  - Modified: `docs/VACANT_RUN.md` (documents `--retry fresh_hint`, referenced by `vrun/` and `cli.py`).
- **Root** (~2 modified):
  - `CHANGELOG.md`: 0.9.2 entry from `redo/rc2`, plus a known-limit bullet for the 600 s per-attempt default (`33d29a409`).
  - `pyproject.toml`: only `addopts = "-q --ignore=tests/fixtures"` (prevents pytest from collecting `tests/fixtures/p02_real_bank/bowling_test.py` as a test); `"vacant_network.reqloop"` was **not** added to `packages`.
- **`tests/`** (+49 added, ~14 modified; 63 files):
  - 45 new product test files + 4 fixture files under `tests/fixtures/p02_real_bank/` + 14 modified product test files covering adapters/restart, audit export, retention/gc, CLI, intake, stepchain/trace/evidence/universal checks, and vrun dialect/unittest/fresh_hint.

- **README and docs that reference measurements** (added after the first version of this file):
  - `README.md`, `README.en.md`, `README.ja.md`: first screen applied, plus the consistency edits in §5; `AGENTS.md`: only the line-number sync in §5.1.
  - `decisions/conclusions/` ×5 (CONFIRM1, CONFIRM1C, UNUSED40, HARDPY26_COLAB, W35_PY) and `ops/redo/results/` ×12 (their REPORT.json/.md). These are the README's link targets; nothing else from `decisions/` or `ops/` is included.

### Deliberately Left Out from `redo/rc2`
- `vacant_network/reqloop/**` (10 files — experimental research loop) and its `pyproject.toml` package entry.
- `docs/reqloop/**` (1 file) and `docs/REAL_SIGNAL_COLUMNS.md` (experiment analysis doc tied to `ops/realrun` & `runs/`).
- `ops/**` (889 files, except the 12 `ops/redo/results/` files above), `runs/**` (498 files), `decisions/**` (10 files; the 5 conclusion files above come from the dev branches, not from `redo/rc2`), `.beads/**` (10 files), `loop/**` (8 files), `audits/**`, `state/**`, `.agents/**`, `.codex/**`, `.cursor/**`, `.github/**`, `.gitignore`.
- Root notes/scratch/agent-config diffs: `W1_NOTES.md`, `W4_NOTES.md`, `W5AC_NOTES.md`, `W5B_NOTES.md`, `REVIEW_restart_attacks.md`, `NOW.md`, `NOW.md.bak.1794109961`, `STATE.md`, `NEXT_AGENT_TASKS.md`, `CLAUDE.md`, and the `redo/rc2` versions of `AGENTS.md` and `README*.md`; this branch edits those files itself, see §5.
- **89 `redo/rc2` test files** that test excluded areas or read `ops/`, `runs/`, `decisions/`, or `.beads/`:
  - 42 reqloop / G3 / G4 / D1 tests (`tests/test_reqloop_*.py` ×39, `test_freeze_g4_specs.py`, `test_g4_preregistration.py`, `test_replay_claims.py`)
  - 2 `ops/redo` harness tests (`test_redo_harness.py`, `test_redo_p_model_calls.py`)
  - 21 `ops/audits` closure/recompute tests (`test_e001..e016_closure_check.py`, `test_e013_recompute.py`, `test_e015_live_verdict_check.py`, `test_l007_closure_check.py`, `test_smoke_closure_check.py`, `test_smoke_opencode_closure_check.py`)
  - 13 `ops/realrun` & `runs/` tests (`test_realrun_*.py` ×8, `test_live_budget_curve.py`, `test_resample_budget_curve.py`, `test_mini_agent_feedback.py`, `test_real_signal_columns_doc.py`, `test_decision_live_v4v5_close.py`)
  - 9 `ops/*` / `.beads` new tests (`test_c6_discrim_check.py`, `test_envelope_compliance.py`, `test_hidden_file_in_workspace_tighten.py`, `test_labd_instance_and_env_audit.py`, `test_repo_beads_shared_db.py`, `test_stepchain_c2_realchain.py`, `test_stray_labd_ps_evidence.py`, `test_stray_labd_root_cause_audit.py`, `test_vlab_tools.py`) + 2 `origin/main` `ops/` test edits left at `origin/main` (`test_cert_drift_gate_r477.py`, `test_eval_orproxy.py`).

## 4. Parity with `redo/rc6`, and the difference from rc5-final

```bash
git diff redo/rc6 HEAD -- vacant_network ':!vacant_network/reqloop'     # empty: byte-identical to redo/rc6
git diff 1d764cc69 HEAD --stat -- vacant_network ':!vacant_network/reqloop'
```

Relative to rc5-final (`1d764cc69`), seven product files differ: `adapters/restart.py`, `adapters/cli.py`, `adapters/run.py`, `audit_export.py`, `cli.py`, `retention.py`, `vrun/demo.py`. What each change is and why the delivery policy is unchanged: `docs/RC5_CHANGES_VS_RC4.md` (rc6 sections) and `tests/adversarial_rc5_repro/POLICY_DIFF_RC6_RESULT.md`. (At `757ade62f` this diff was empty: rc5 final was byte-identical to `1d764cc69`.) Relative to rc4 (`652c50d36`), rc5 changed four files (+5955/−497).

## 5. README / Doc Edits (applied)

1. **Line-number sync for `acceptance.py`** (applied in `f1f5ac440`): `vacant_network/vrun/acceptance.py:481` → `:1110`
   in `README.md` ×2, `README.en.md` ×2, `README.ja.md` ×2 and `AGENTS.md` ×1. In 0.9.2, line 1110 holds
   `"all_pass": bool(total > 0 and passed == total and complete)`. `tests/test_vrun_reexport.py` passes.
2. **`vacant do <agent> --prompt "…"` behaviour** (applied in all three languages): the sentence that described
   `vacant do` only as submitting into the intake now says this happens for projects with a contract. Without a
   contract, 0.9.2 runs the zero-config restart mode and no longer fails with "no task contract found". Checked
   against `cli.cmd_do`: no contract found ⇒ `_do_restart`.
3. **Hook mode vs restart mode** (applied in all three languages): the old zero-config section is retitled "another
   way to use it: hooks". A sentence says it neither restarts nor runs tests, and its measurement table is labelled
   as hook-mode numbers. The first screen describes the restart mode.
4. **First screen** (applied in all three languages; see §0.1). The English and Japanese versions were translated
   from the Chinese and then checked: all 116 numeric tokens and all 5 links appear in the same order in all three.
5. Not applied (optional): a CLI overview of `vacant audit list|show|export` (`docs/AUDIT_RECORD_V1.md`),
   `vacant gc` / `vacant usage` (`docs/RETENTION.md`) and `vacant --version`.

## 6. Open items for the human

- Approve, or reject, the README wording (§0.1). It contains efficacy sentences, each with its conditions and
  links to its conclusion file.
- Approve pushing this branch for review. The pre-push hook currently rejects it (§0.3); `main` and PyPI stay
  untouched until separately approved.
- The artifact up for approval is rc6 (`b1ca9b1ff`, `a575c661…`); the experiments since 11/22 measure rc5-final (`5bbc57af…`), which differs only in messages, output and interrupt handling (§0.2).
- confirm2 (on 1004) and confirm2c (on Colab) measure the **previous** candidate `37005ec2…`, which is rc4 code, not the artifact under review. rc5 differs in 4 product files (+5955/−497). The differences, and the evidence that the delivery policy is unchanged, are in `docs/RC5_CHANGES_VS_RC4.md`. The README says this and quotes no numbers for those batches yet.
