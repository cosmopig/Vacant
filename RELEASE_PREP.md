# Vacant 0.9.2 Release Prep (`release/0.9.2-prep`)

Prepared from `origin/main` (`c097899e7`, 0.9.1) by cherry-picking product code, tests, and user docs from `redo/rc2` (`a92adc2a8`, 0.9.2), then rc3.1 (`5d8892020`: the agent's copy reaches the project's `node_modules` via a symlink so it can run `npm test`) and rc4 (`652c50d36`: that `node_modules` is read-only during attempts and checks, and any change stops the run). Not pushed, not published, `README*.md` untouched.

## 1. Test Verification

Command run with `/home/user1/dev/Vacant/.venv/bin/python`:

```bash
PYTHONPATH=. /home/user1/dev/Vacant/.venv/bin/python -m pytest -q tests/
```

*(Note: `pyproject.toml` sets `addopts = "-q --ignore=tests/fixtures"`, so passing `-q` invokes `-qq` and suppresses pytest's final footer line. Outcomes below are tallied directly from the full run output.)*

- **All 59 added/modified 0.9.2 product test files** (`tests/` diff minus `tests/fixtures/`): **1171 passed, 1 skipped, 0 failed** (exit 0).
- **Full `tests/` suite** (4563 tests): **4494 passed, 67 skipped, 2 failed** (exit 1). Both failures are in pre-existing `origin/main` tests, not weakened:
  1. `tests/test_vrun_reexport.py::test_the_doc_line_numbers_still_point_at_the_all_pass_line` — `README.md` (L840, L974), `README.en.md` (L979, L1127), `README.ja.md` (L870, L1007), and `AGENTS.md` (L417) still cite `vacant_network/vrun/acceptance.py:481`, whereas `"all_pass": bool(total > 0 and passed == total and complete)` moved to line `1110` in 0.9.2. Left failing because `README*.md` was intentionally kept as on `origin/main` (see §5).
  2. `tests/test_twin_vm_retention.py::test_loop_refuses_enclosure_with_store_inside_repo` — pre-existing `ops/exhibit/twin/twin_loop.sh` test; in a fresh git worktree, `ops/exhibit/twin/store/` does not exist before line 144 (`cd "$(dirname "$DB")" 2>/dev/null && pwd`), so the repo-enclosure guard evaluates empty string and skips exit 2. (Test-created `ops/exhibit/twin/store/` was cleaned up afterwards.)

**Excluded test function in included test file:**
- `tests/test_adapters_restart.py::test_policy_matches_the_harness_policy` was removed because it dynamically loads `ops/redo/redo.py` (excluded from this release branch). The other 14 unit/security/CLI tests in `tests/test_adapters_restart.py` remain and pass.

## 2. Wheel Build & Fresh-Venv Smoke Check

- **The artifact to be reviewed and (after approval) published:** `~/dev/ops/release_0.9.2/2c9791759/vacant_network-0.9.2-py3-none-any.whl`
  - SHA256: `37005ec2aa91af874f6697d7ea55434ba6889c5e116ad9de05eb06aca7d4ac2c` (also in `SHA256SUMS` next to it)
  - Built from `release/0.9.2-prep` at `2c9791759`; later commits on the branch change only this file.
  - 125 entries; 0 `reqloop`, 0 `ops/`.
  - Each candidate has its own directory and is never overwritten (rc3: `~/dev/ops/rc3_dist`, rc4: `~/dev/ops/rc4_dist`, read-only).
- Fresh venv install of that file: `vacant --version` → `vacant 0.9.2`; `vacant do --help` → exit 0.
- **README applied (2026-11-21): new candidate `~/dev/ops/release_0.9.2/f1f5ac440/vacant_network-0.9.2-py3-none-any.whl`**
  - SHA256: `a4ce06616b8fc3cbc869da1f5eb06e81658c336cbf3c75b039eb21d960418f75` (in `SHA256SUMS` next to it; directory read-only).
  - Built from a clean `git archive` of `release/0.9.2-prep` at `f1f5ac440`. The product code is identical to `2c9791759`
    (`git diff 2c9791759 f1f5ac440 -- vacant_network pyproject.toml` is empty).
  - Compared file by file with `37005ec2…`: 125 = 125 entries, and only two differ. One is `dist-info/METADATA`,
    whose long description is `README.md`; its headers are identical. The other is the METADATA line in
    `dist-info/RECORD`. The other 123 files are byte-identical.
  - Fresh venv: `vacant --version` → `vacant 0.9.2`; `vacant do --help` → exit 0.
  - The running experiments (confirm2 on 1004, confirm2c and atimeout on Colab) stay bound to `37005ec2…`. Their
    results apply to this file too, because it runs the same code.
- Smoke with that file — the rc3.1 review reproduction (agent rewrites `node_modules/helper` through the copy's symlink,
  first plainly, then after chmod-ing it writable): exit 43, message lists `helper/index.js`, `m.js` unchanged, nothing written back.
- (The earlier `e9daa4ee…` wheel in /tmp predates rc3.1/rc4 and is superseded.)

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
  - `CHANGELOG.md`: 0.9.2 entry from `redo/rc2`.
  - `pyproject.toml`: only `addopts = "-q --ignore=tests/fixtures"` (prevents pytest from collecting `tests/fixtures/p02_real_bank/bowling_test.py` as a test); `"vacant_network.reqloop"` was **not** added to `packages`.
- **`tests/`** (+49 added, ~14 modified; 63 files):
  - 45 new product test files + 4 fixture files under `tests/fixtures/p02_real_bank/` + 14 modified product test files covering adapters/restart, audit export, retention/gc, CLI, intake, stepchain/trace/evidence/universal checks, and vrun dialect/unittest/fresh_hint.

### Deliberately Left Out from `redo/rc2`
- `vacant_network/reqloop/**` (10 files — experimental research loop) and its `pyproject.toml` package entry.
- `docs/reqloop/**` (1 file) and `docs/REAL_SIGNAL_COLUMNS.md` (experiment analysis doc tied to `ops/realrun` & `runs/`).
- `ops/**` (889 files), `runs/**` (498 files), `decisions/**` (10 files), `.beads/**` (10 files), `loop/**` (8 files), `audits/**`, `state/**`, `.agents/**`, `.codex/**`, `.cursor/**`, `.github/**`, `.gitignore`.
- Root notes/scratch/agent-config diffs: `W1_NOTES.md`, `W4_NOTES.md`, `W5AC_NOTES.md`, `W5B_NOTES.md`, `REVIEW_restart_attacks.md`, `NOW.md`, `NOW.md.bak.1794109961`, `STATE.md`, `NEXT_AGENT_TASKS.md`, `AGENTS.md`, `CLAUDE.md`, `README.md`, `README.en.md`, `README.ja.md`.
- **89 `redo/rc2` test files** that test excluded areas or read `ops/`, `runs/`, `decisions/`, or `.beads/`:
  - 42 reqloop / G3 / G4 / D1 tests (`tests/test_reqloop_*.py` ×39, `test_freeze_g4_specs.py`, `test_g4_preregistration.py`, `test_replay_claims.py`)
  - 2 `ops/redo` harness tests (`test_redo_harness.py`, `test_redo_p_model_calls.py`)
  - 21 `ops/audits` closure/recompute tests (`test_e001..e016_closure_check.py`, `test_e013_recompute.py`, `test_e015_live_verdict_check.py`, `test_l007_closure_check.py`, `test_smoke_closure_check.py`, `test_smoke_opencode_closure_check.py`)
  - 13 `ops/realrun` & `runs/` tests (`test_realrun_*.py` ×8, `test_live_budget_curve.py`, `test_resample_budget_curve.py`, `test_mini_agent_feedback.py`, `test_real_signal_columns_doc.py`, `test_decision_live_v4v5_close.py`)
  - 9 `ops/*` / `.beads` new tests (`test_c6_discrim_check.py`, `test_envelope_compliance.py`, `test_hidden_file_in_workspace_tighten.py`, `test_labd_instance_and_env_audit.py`, `test_repo_beads_shared_db.py`, `test_stepchain_c2_realchain.py`, `test_stray_labd_ps_evidence.py`, `test_stray_labd_root_cause_audit.py`, `test_vlab_tools.py`) + 2 `origin/main` `ops/` test edits left at `origin/main` (`test_cert_drift_gate_r477.py`, `test_eval_orproxy.py`).

## 4. Parity with `redo/rc2` (`vacant_network` excl. `reqloop`)

```bash
git diff 652c50d36 HEAD -- vacant_network ':!vacant_network/reqloop'
```

**Empty (0 differences).** Every included product file under `vacant_network/` is byte-identical to `redo/rc2` (`652c50d36`, rc4).

## 5. Proposed (Not Applied) README / Doc Edits

1. **Line-number sync for `acceptance.py` (fixes `test_vrun_reexport.py` failure, zero claim changes):**
   - Update `vacant_network/vrun/acceptance.py:481` → `vacant_network/vrun/acceptance.py:1110` at:
     - `README.md` L840, L974
     - `README.en.md` L979, L1127
     - `README.ja.md` L870, L1007
     - `AGENTS.md` L417
   - Reason: `"all_pass": bool(total > 0 and passed == total and complete)` shifted from line 481 to line 1110 in 0.9.2 (`redo/rc2` already contains this exact update in `README*.md`).
2. **`README.md` L93–94 (`vacant do <agent> --prompt "…"` behaviour change):**
   - Current text describes `vacant do` only as submitting into intake (contract flow).
   - In 0.9.2, running `vacant do <agent>` *without* a contract no longer fails with "no task contract found"; it runs zero-config restart mode (isolated copy, project tests or `--check`, up to 3 attempts, protected test/manifest files, signed receipt) and writes back the delivered attempt.
3. **`README.md` CLI overview (new 0.9.2 user-facing commands):**
   - Optionally document `vacant audit list|show|export` (spec: `docs/AUDIT_RECORD_V1.md`), `vacant gc` / `vacant usage` (spec: `docs/RETENTION.md`), and `vacant --version`.

## 6. Open items for the human (not applied)

- `tests/test_vrun_reexport.py` fails on this branch only because README/AGENTS line-number citations (481 → 1110) were left untouched per "README 先不動"; §5.1 is a mechanical line-number sync with no claim change.
- No efficacy sentence is added anywhere. Measured numbers (confirm1 / confirm1c EFFECTIVE, conditions) live in the dev branch under `decisions/conclusions/`; wording for README needs explicit approval.
- Not pushed, not published to PyPI.
