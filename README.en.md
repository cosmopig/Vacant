<p align="center"><img src="https://raw.githubusercontent.com/cosmopig/Vacant/main/docs/assets/vacant-8bit.svg" width="720" alt="VACANT"></p>

<p align="center">
  <a href="README.md">繁體中文</a> ·
  <b>English</b> ·
  <a href="README.ja.md">日本語</a>
</p>

# Vacant

**Run a coding agent inside a copy of your project and accept the result with your project's own tests; if it fails, throw away the copy and start over (up to 3 times). If an attempt passes, ship that one; if none pass, return the one that passed the most tests and state plainly that not all tests passed.**

> ⚠ **Not released yet.** `vacant-network` on PyPI is 0.9.1; the behaviour on this page (zero-config `vacant do` restart mode and so on) is on the GitHub `auto/redo` branch and has not been released (0.9.2 will not be published; the next release is 1.0.0). To use it, install from that branch (first line).

```bash
pipx install "git+https://github.com/cosmopig/Vacant.git@auto/redo"
cd your-project && vacant do pi --prompt "fix calc.add"     # also supports claude / codex / opencode, or --cmd 'any CLI {prompt}'
vacant do claude --prompt "fix calc.add"                   # if what you have is Claude Code
```

- Acceptance is your project's own: unittest / pytest (using the project's interpreter and `.venv`), `npm test`, cargo and go (experimental, see below), or `--check "<command>"`.
- Test files, test config (`conftest.py`, `pytest.ini`, `package.json`, `.npmrc`, etc.) and the scripts the check command runs are restored to their starting state before each check ("kept fixed" in the message); if the agent edited them, those edits are not written back and are listed. When not every project file the check runs could be traced, the message says "inputs not fully traced".
- Every attempt (failures included) is signed into an offline-verifiable record: `vacant audit list`. ⚠ The record protects against tampering after the fact, not against forgery by a program running as you on the same machine (including the agent): the signing key is a file you can read, so it can too.
- Projects with no tests: runs once and states plainly that "nothing was checked".

## What was measured (state the conditions together)

**The rc6-final to be released has no real-model batch of its own.** Every row below names the version it measured. rc6-final differs from rc5-final only in messages, output, interrupt handling and gc retention; which attempt is chosen, what is delivered, attempts and time limits, and how acceptance runs are the same (policy differential with both versions installed from their wheels: 13/13 identical, see [`docs/RC5_CHANGES_VS_RC4.md`](docs/RC5_CHANGES_VS_RC4.md)).

**Where it helps (plain words):** a gain was measured in the batches marked "difference": confirm1 / 1c / 2 / 3 on the same 34 polyglot Python tasks (native 47–61%), hardjs34 (native 73%), E4B (native 47%) and unused40 (native 92%, small gap). Some batches with a similar native pass rate measured none: W3-5 Python (native 60%, only 9 tasks) and confirm2c (native 56%); hardpy26 at native 88% measured none either. confirm2c ran on a slow backend (Colab L4, 46.7 s per turn on average) and 75% of its inner attempts hit the 600 s cap; that batch also changed the backend and did not manipulate the cap, so whether the cap is the cause is not known yet. The running atimeout batch (same machine, only the cap changed: 600 vs 900 s) and later batches are meant to answer it.

All are pre-registered paired experiments (native pi in one run vs `vacant do pi`, same 1800 s total; exact two-sided McNemar), each judged on its own: p-values are not pooled, and no single batch may be quoted alone. The models are gemma-4 QAT; 1003 and 1004 are two machines with one RTX 3090 each running local models in LM Studio (llama.cpp).

| Batch | Version measured | Tasks | Model / backend | Native pi | `vacant do pi` | Native only / Vacant only | p | Verdict |
|---|---|---|---|---|---|---|---|---|
| confirm1 | pre-0.9.2 code + Vacant's pi extension | polyglot Python, 34 tasks × 5 | 12B / 1003 | 89/170 | 105/170 | 13 / 29 | 0.0195 | difference |
| confirm1c | same | same | 12B / 1004 | 80/170 | 103/170 | 6 / 29 | 0.000117 | difference |
| confirm2 | rc4 code (wheel `37005ec2`), no extension | same | 12B / 1004 | 86/170 | 109/170 | 11 / 34 | 0.000824 | difference (two P cells hit a local OOM and were counted; sensitivity analysis without those two pairs p=0.000388) |
| confirm2c | same | same | 12B / Colab L4 (slow backend) | 96/170 | 98/170 | 18 / 20 | 0.87 | no difference measured |
| confirm3 | rc5-final, no extension | same | 12B / Colab A100 | 104/170 | 120/170 | 7 / 23 | 0.0052 | difference |
| unused40 | rc1, no extension | unused exercism Python, 40 tasks × 5 (on the easy side) | 12B / 1004 | 184/200 | 192/200 | 1 / 9 | 0.0215 | difference |
| hardpy26 | rc3.1, no extension | unused Python, difficulty ≥4, 26 tasks × 5 | 12B / Colab L4 | 114/130 | 116/130 | 3 / 5 | 0.73 | no difference measured (native 88%, near ceiling) |
| E4B | rc5-final, no extension | same 26 tasks | **4B-class (E4B)** / Colab L4 | 61/130 | 84/130 | 8 / 31 | 0.000294 | difference |
| W3-5 Python | rc4, no extension | 106 tasks screened, 9 where native was unstable × 5 (tasks were picked by native performance) | 12B / Colab L4 | 27/45 | 25/45 | 6 / 4 | 0.75 | no difference measured (9 tasks only, underpowered) |
| hardjs34 | rc4, no extension | exercism JavaScript, difficulty ≥4, 34 tasks × 5 | 12B / 1003 | 124/170 | 140/170 | 1 / 17 | 0.000145 | difference |

Always say these together with the table:
- **The same 34 tasks were used many times** (confirm1 / 1c / 2 / 2c / 3): those rows are replications on one task set, not evidence of generalisation.
- **Read backend speed next to the outcome** (side by side, not cause and effect): confirm2c (Colab L4) averaged 46.7 s per turn and 75% of inner attempts hit the 600 s cap; no difference was measured. Local 1004 at jobs 1 (confirm1c, confirm2: about 11 s per turn on average, 36% and 35% capped), hardjs34 on 1003 (30%) and E4B, also on Colab L4 (about 10 s, 2%), did show one; confirm1 on 1003 at jobs 2 showed one with 67% capped. confirm3 (A100) sits in between: its median is in the local range, but its mean and tail are slower than local, with 43% capped.
- **E4B and hardpy26 use the same tasks**, both on Colab L4: hardpy26 (12B, jobs 6, rc3.1) native 88%, no difference measured; E4B (4B-class, jobs 2, rc5-final) native 47%, difference measured. Model, concurrency and version all differ between the two, so they are shown side by side, not pooled, and must not be read as "a smaller model makes the gain appear".
- **JavaScript (npm) has rc4 numbers only** (hardjs34). From rc5 on, the agent gets its own `node_modules` copy per attempt, whereas rc4 used a shared read-only cache; the only rc5-final JS batch (on Colab) was voided, so the rc5/rc6 JS path has no real-model numbers.
- **The pytest and `--check` paths have no real-model numbers at all.** The product command has real-model numbers for pi only (the `vacant do opencode` batch is still running and nothing is written until it is in; claude and codex have none).
- Cost: restart mode makes more model calls than native (e.g. confirm2 64.1 vs 40.7 on average, confirm3 26.4 vs 17.8, E4B 21.5 vs 9.7): what it buys is delivery rate, not saved compute.
- Where native already passes most tasks (unused40 92%, hardpy26 88%) the difference is small or not measured. Voided batches (confirm1b, W3-5 JS twice) are not in the table; see `ops/redo/results/void/`.
- Conclusion files (each row's verbatim quotable sentence, known limits and backend speed): [`CONFIRM1`](decisions/conclusions/CONCLUSION_20261120_CONFIRM1.md), [`CONFIRM1C`](decisions/conclusions/CONCLUSION_20261121_CONFIRM1C.md), [`CONFIRM2`](decisions/conclusions/CONCLUSION_20261124_CONFIRM2.md), [`CONFIRM2C`](decisions/conclusions/CONCLUSION_20261122_CONFIRM2C.md), [`CONFIRM3`](decisions/conclusions/CONCLUSION_20261124_CONFIRM3.md), [`UNUSED40`](decisions/conclusions/CONCLUSION_20261121_UNUSED40.md), [`HARDPY26_COLAB`](decisions/conclusions/CONCLUSION_20261121_HARDPY26_COLAB.md), [`E4B_HARDPY26`](decisions/conclusions/CONCLUSION_20261122_E4B_HARDPY26.md), [`W35_PY`](decisions/conclusions/CONCLUSION_20261121_W35_PY.md), [`HARDJS34`](decisions/conclusions/CONCLUSION_20261124_HARDJS34.md).

## What it does not do

- Does not judge whether an answer is right: bugs not covered by the tests are invisible to it. Data files read by tests and helper modules imported by tests can still be modified by the agent.
- Not a sandbox: the agent runs with your permissions. Copy isolation guards against accidental write-back, not a malicious agent. The agent gets its own copy of `node_modules`; the project's copy is checked before every check, and if it was modified the run stops and nothing is written back. Changes the agent makes to your project outside the copy are listed when detected, not reverted.
- Receipts do not protect against same-machine forgery: see the note above. Full list of known limits with repro scripts: [`docs/KNOWN_LIMITS_0.9.2.md`](docs/KNOWN_LIMITS_0.9.2.md).
- Does not save money or speed things up: failed attempts restart, so model calls go up.
- Cannot stop the code under test from tampering inside the check's process: the check and the code under test run in the same process, so the code under test can patch the test framework when it is imported (e.g. replace `assertEqual`). This is not detected and produces no notice.
- Does not extend a single run: each attempt defaults to at most 600 s (1800 s total). Tasks that need longer in a single run to finish will be cut off, and restarting hits the same limit (on the 9 hard Python tasks, 63% of inner attempts hit it); machines with slow inference hit it more often. For such work, raise `--attempt-timeout` (per attempt) and `--timeout` (total).


## Another way to use it: install hooks and keep using your agent as usual (zero-config, 0.9.0, v3.7)

This section is **hook mode**: it does not restart and does not run your tests; it only records, and checks once when the agent says it is done. `vacant do` above is **restart mode**; both can be installed together, and their measured numbers are kept separate (the table below is for hook mode).

```bash
pipx install vacant-network   # 0.9.0 is the zero-config release. No pipx? `sudo apt install pipx` (Ubuntu/Debian) or `brew install pipx` (macOS)
vacant do claude --prompt "Fix the failing tests without editing test files"   # run one task in an isolated copy, verify, write back, and sign a receipt (or `--cmd` for any CLI)
vacant install                # finds pi / Claude Code / OpenCode / Codex on this machine and adds one hook to each (undo: `vacant uninstall`)
vacant dashboard --open       # optional: see every Vacant status on this machine (hooks, recorded projects, each send-back and delivery note; read-only)
```

**Run `vacant uninstall` before removing the package** (then `pipx uninstall vacant-network`): removing only the package leaves
the hooks in your agents' config, and they fail on every event. `vacant uninstall` keeps `~/.vacant` (signing keys, step records,
events, backups of your original config); `vacant uninstall --purge` deletes it too.

Then open your agent as usual. **No contract, config file, key or environment variable.** For pi, `vacant install` puts a single
extension file into pi's own config directory (`extensions/vacant.ts`); it does not replace the agent or wrap the model endpoint.

It does two things:

1. **Records every step** — each tool call, which files were read, what changed in the workspace — into a signed record
   (`~/.vacant/trace/`). It stays silent while the agent works; when nothing is wrong, every model request is
   **byte-identical** to not having Vacant installed.
2. **Checks once, when the agent says it is done** — from the record only — and sends it back in the same session (at most two
   rounds per request) only for near-certain problems:
   - a file the request asked for does not exist (named in the prompt, or in a file you pointed at, e.g. `contract.md` says "write `solution.py`"; v3.7)
   - a failed step was skipped over (a red test script followed by a green run does not count; v3.7)
   - "tests pass" does not match the record (any test script counts, e.g. `sh run_tests.sh`; v3.7)
   - a concrete value has no source in anything this task read or ran (only when you supplied data)
   - a file you named was never opened (unless you pasted its full text into the request)

Everything else goes into a delivery note for you (`~/.vacant/trace/projects/<project>/delivery.md`), never to the model or your
project. **It does not judge whether an answer is right.** The turn-budget reminder (v3) is **off by default** since v3.6;
`vacant install --budget-reminder` turns it on.

### What hook mode measured (real models, installed with the two commands above — always quote the conditions)

| Batch | Setup | not installed → installed | How to read it |
|---|---|---|---|
| DABstep 77 tasks × 3 (2026-10-02, pre-registered) | gemma-4-12b QAT on vLLM (Colab G4), pi 0.87.1 `--print`, **15-turn cap** | 42.0% → **53.2%** (p = 0.0028) | The gain is runs where the agent said it was done without writing the answer file (42/231 without Vacant, 0 with). Correct answers turned wrong by Vacant: **0**. ⚠ The Vacant arm scored about the same as on the GGUF backend on 2026-09-26; the not-installed arm is what changed. The task set was chosen because it had shown an effect before — not a hold-out. |
| Task-oriented 94 tasks × 2 (2026-10-02, pre-registered) | DABench / DataBench / Polyglot Python, same setup **without a turn cap** | 72.3% → 75.0% (p = 0.36) | No measured difference; "said done without the file" only 5/120 |
| Same, GGUF + LM Studio (2026-10-03, interim) | two RTX 3090 | 119 → 124 of 188 (p = 0.37) | No measured difference; "said done without the file" 0 |
| Earlier: paid DABstep (09-25), 100 unseen hard tasks (09-28), 920 coding tasks on Colab (09-28, v3.6.1) | see conclusions | no measured difference | the v3.6.1 false send-backs (ran `run_tests.sh`, still "no test run") are fixed in v3.7: 0/23 in the smoke |

⚠ **Do not read this as "Vacant makes agents better"**, nor as "it does nothing": what it catches is "said done without writing the
requested file"; where that is common (turn caps, some inference engines) a difference shows up, where it is rare it does not.
Wrong decisions with a source for every step, and runs cut off by a time limit, are outside what it can see. Known limits: a provided
test script that stays red until the agent says done is not sent back; only pi was measured with a real model, all via `pi --print`
(the interactive TUI was verified with scripted models).
Conclusions: `decisions/conclusions/CONCLUSION_20261002_COLAB_DABSTEP_V37.md`, `CONCLUSION_20261002_COLAB_TASK3_V37.md`,
`CONCLUSION_20261003_VACANTDEV_TASK3_INTERIM.md`, `CONCLUSION_20260925_ZERO_CONFIG_DABSTEP.md`, `CONCLUSION_20260926_ZERO_CONFIG_V3_LOCAL.md`.

## Wrapping a task with `vacant do` (isolated workspace, fixed tests, receipts)

If you do not want to install persistent hooks, wrap a single run with `vacant do` (zero-contract restart mode). It runs a baseline check before the agent starts, copies the project into an isolated workspace for the agent to edit, restores kept-fixed test and config files before every check, writes the delivered attempt back to your project, and signs a receipt.

```bash
vacant do claude --prompt "Fix the failing tests in tests/test_cart.py without editing test files"
vacant do claude --prompt-file task.md
vacant do --cmd 'devin -p -- {prompt}' --prompt "Fix the failing tests"   # any CLI agent ({prompt} is safely substituted)
vacant do claude --prompt "Fix the API" --check "npm run test:ci" --protect "fixtures/**"
vacant do claude --prompt "Fix the API" --attempt-timeout 600 --timeout 1800 --stream
```

### Common flags

| Flag | Purpose |
|---|---|
| `--cmd '<command>'` | Run any external CLI (e.g. Devin or a custom script); `{prompt}` receives the task prompt and `{workspace}` receives the isolated copy path |
| `--prompt-file <file>` | Read the task prompt from a file instead of `--prompt` |
| `--check '<command>'` | Custom shell command used as acceptance (exit `0` = pass); when omitted, Vacant auto-detects pytest / unittest / npm / etc. |
| `--protect <path_or_glob>` | Extra file, directory, or glob to keep fixed (repeatable): restored before every check and never written back |
| `--attempt-timeout <sec>` | Per-attempt time limit (default `600` s); cuts off a single attempt when reached |
| `--timeout <sec>` | Total run budget across all attempts (default `1800` s, up to 3 attempts; each attempt stays within the remaining budget) |
| `--stream` | Stream agent stdout/stderr directly to the terminal while running (off by default) |

> **cargo and go: experimental support.** The basic cases were tested live and work (a correct fix is accepted, a wrong one rejected, the baseline is judged, tampering with a test file or the manifest is caught). It gets these wrong: `Cargo.lock` / `go.sum` are not kept fixed (changes are written back; a broken one makes even a correct fix fail); cargo auto-detection keeps only the root `Cargo.toml` fixed; a `go.work` added by the agent enters the check and can make a correct fix fail; a deliberately added `build.rs` (cargo) or a new test file with a `TestMain` (go) can make a wrong implementation pass. Details and repros: [`docs/KNOWN_LIMITS_0.9.2.md`](docs/KNOWN_LIMITS_0.9.2.md) items 15–19; fixes are planned for 0.9.3.

### Exit codes

| Exit code | Meaning |
|---|---|
| `0` | Acceptance passed and was written back (or the project had no executable acceptance and ran once) |
| `40` | Not all acceptance checks passed after all attempts; the best (or latest) attempt was written to your project, with the first failing test and reason printed |
| `43` | Environment or conflict void (project not writable, unreadable files, acceptance runner cannot start, `node_modules` modified, or write-back overlapped concurrent project edits); **nothing was written back** |
| `130` | Interrupted (Ctrl-C / `SIGINT` / `SIGTERM`): agent process group and detached descendants killed, **project unchanged**, signed receipt recorded as `interrupted` |

### Watching output, where files & receipts live, and summary markers

- **Watching live agent output**: Each attempt prints the path to `attempt_N/logs/agent_stdout.log` so you can follow it with `tail -f <path>`, or pass `--stream` to stream stdout/stderr directly to the terminal.
- **Workspaces and results**: Per-attempt workspaces, logs, and `result.json` are stored under `$VACANT_WORK/restart-*/` (default `~/.vacant-work/`). After an interrupt, that directory is kept for inspection and is safe to delete.
- **Signed receipts and audit**: Ed25519 signature chains live in `$VACANT_HOME/trace/projects/<project_key>/chain.ndjson` (default `~/.vacant/`). Inspect them with `vacant audit list` and `vacant audit show <record_id>` (which displays per-attempt results and the first failing test when recorded).
- **Meaning of `N/M` and `+` / `~` / `-`**: `N/M` means `passed/total` tests (e.g. `8/9` = 8 of 9 passed; exit-code-only checks such as `npm` or `--check` report pass/fail only with no per-test count). In the changed-files list, `+` = added, `~` = modified, `-` = deleted.

> **Honest boundary (do not assume restart boosts strong cloud models the same way)**: Strong cloud agents usually pass on the first attempt (in 8 real-agent runs across Claude Code and Devin: the 6 on projects with tests all passed on attempt 1; the other 2 were projects with no tests, so nothing was checked). For them, Vacant's value is the **baseline check, kept-fixed tests, and signed receipts**; the restart pass-rate gain is mainly on **weaker local models**.

## Plugging into your agent: pi / Claude Code / OpenCode / Codex (from 2026-09-24)

The 2026-09-24 external review was right on one point: **a refusal verdict is not a blocked
delivery**, and the model channel is not what the four agents have in common. This release
makes the intake real (`vacant_network/intake/`) and plugs it into the four agents
(`vacant_network/adapters/`) **without looking at model traffic at all**. Decision record:
[`decisions/DECISION_20260924_UNIVERSAL_INTAKE.md`](decisions/DECISION_20260924_UNIVERSAL_INTAKE.md).

```bash
vacant contract quick --deliverable report.md --input data/sales.csv \
    --must "Recommendation" --total amount --lock
#   one line for the things you care about (besides two safety checks — the deliverable exists, no
#   credential files — only what you write is a required check; --total reads the number after
#   'Total' in the report, or after your own label: --total amount=Revenue; a wrong column, a column
#   the check cannot read, or a totals row is reported right there; --lock pins inputs and signs)
#   more kinds of checks: vacant contract init …, then edit the claims in
#   .vacant/contract.json (exists, sections, recomputed numbers, citations, your own
#   command, human review, ...), then
vacant contract lock          # pin source data / acceptance suite by sha256 and sign the
                              # contract with the owner key (release only follows a locked
                              # contract; edit it ⇒ lock again)
vacant install                # add hooks to pi / Claude Code / OpenCode / Codex (reversible; add --skill for the skill)
pi                            # use your agent as usual — no `vacant` on its command line
vacant release                # the recipient re-checks everything, publishes, reads back
vacant task report            # terminal state of every task ever opened (void and held included)
```

No hooks needed at all: in a project with a contract, `vacant do <agent> --prompt "..."` runs the
agent's headless mode in an isolated workspace and submits the result to the intake (without a
contract, from 0.9.2 on it runs the zero-config restart mode from the top section instead of
reporting "no task contract found"); any CLI works with `vacant do --cmd '... {prompt} ...'`;
closed-source services and human uploads go through `vacant intake serve` (HTTP; a submitter
cannot supply the verdict).

Four real agents + a scripted fake model (**L-fake**; Vacant never touches model traffic), one
non-code task (report sections, a total recomputed from a pinned CSV, citations that must resolve
with quotes found verbatim in snapshots the owner pinned) —
[`ops/intake/evidence_20260924/SUMMARY.md`](ops/intake/evidence_20260924/SUMMARY.md):

| | pi 0.87.1 | Claude Code 2.1.281 | OpenCode 1.18.32 | Codex 0.156.1 |
|---|---|---|---|---|
| wrong report (total 999) written to the destination by `vacant release`? | no | no | no | no |
| right report accepted and read back at the destination? | yes | yes | yes | yes |
| pre-delivery feedback reached the model (hooks)? | yes | yes | **no** (`opencode run` exits at the first idle; the interactive TUI and `vacant do` do, measured 2026-09-25, see the accountable-trace section) | yes |
| contract-forbidden `git push` denied by the agent's own hook, no side effect? (persistent install and `vacant do` per-run injection, both measured) | yes | yes | yes | yes |
| the Vacant skill's description appears in the requests the model received? | yes | yes | yes | yes |
| user's original config byte-identical after uninstall and after a per-run-injection run? | yes | yes | yes | yes |

⚠ **Do not read this table as**: "the agent cannot bypass Vacant" (agents can remove hooks and
shell can evade string rules — the guarantee is at the recipient only), "Vacant makes agents
better" (the fix after feedback is **scripted**, not model capability), or "holds with real
models" (this round is L-fake), or "the destination has only this one write path" (a `dir:`
destination is an ordinary directory under the same account; that takes deployment: another
account, ACLs, branch protection). This round ran **after the adversarial review fixes** (five
lenses, 60 findings each reproduced; fixed and not-fixed are listed in the decision's §十一).
The old resident model-channel install still exists
(`vacant possess install`, or `vacant install --observe-model`) but it no longer decides acceptance.

## Tracing the error back to the step that caused it (accountable trace, from 2026-09-24)

The intake answers "is this deliverable acceptable". In a project with a contract, Vacant also
records **every step** of the agent into a signed chain (the four agents' native hooks plus
Vacant's own before/after view of the workspace, so files written by shell commands are attributed
too). When a check fails it:

1. locates the problem (file, line, value);
2. traces it: which step wrote it → **re-runs the same check** on the rebuilt state before and after
   that step → where the value was read from (a given input, a sub-agent's reply, a command's output,
   a script the agent wrote, a web page, the task message);
3. tells the agent at the end of the turn **where, what was expected, and at which step the value
   first appeared** — never who (KS-1);
4. does not let it drown: when the agent will not be asked to continue, open issues go to the human
   (Claude Code `systemMessage` and a report);
5. consequences: only **provable** faults touch an actor's reputation (no slash; a person can dismiss
   a finding and the effect reverses exactly); input faults are tallied on the source; changes no
   recorded step explains are **accountability gaps** and blame nobody. Routing is advice to the
   human, or `vacant do --agent auto`.

```bash
vacant trace show                        # every step: who, which tool, what it wrote; gaps
vacant trace report --check              # the open issues (grade, evidence, step, source)
vacant trace blame report.md:3           # which step put this value here, and from where
vacant flag report.md:2 "the mayor is Alice"   # a person points at a wrong place (signed)
vacant trace actors                      # per agent configuration: runs, accepted, provable faults
```

Four real agents × six planted faults, including a sub-agent and a wrong web page (L-fake):
[`ops/accountability/evidence_20260924/README.md`](ops/accountability/evidence_20260924/README.md) —
**33/33 attributions correct** (the sub-agent case points at the sub-agent's own step); the located feedback reached the model's next request on Claude Code,
Codex and pi (not on `opencode run`, a known boundary); 0/33 feedback texts named an actor.
The same scenarios through `vacant do`: 25/25 (OpenCode gets the feedback too). A person typing into the four agents'
**interactive TUIs** (real TUIs in tmux, including a multi-turn case): attribution, feedback reaching the model, feedback
shown on the person's screen and acceptance after the fix are all 16/16 — OpenCode's interactive TUI does get pre-delivery feedback.
Decision: [`decisions/DECISION_20260924_ACCOUNTABLE_TRACE.md`](decisions/DECISION_20260924_ACCOUNTABLE_TRACE.md).

⚠ **Do not read this as**: "Vacant catches every error" (reads are a lower bound; only recorded steps),
"the trace is always right" (value matching can be fooled by coincidence — that is why only a re-run
flip is `provable` and carries consequences), or "outputs get closer to the requirement with real
models" (this round is L-fake; that is the
[R536 preregistration](decisions/prereg/PREREG_20260924_R536_LOCALIZED_FEEDBACK.md), a draft awaiting sign-off).

## ⚠ Read this before installing: `pip install vacant` does not install this project

The `vacant` name on PyPI (measured 2026-09-19: version 0.4.15, a 7.5 MB
`cp311-abi3-manylinux` native wheel) is **somebody else's** package — its own Summary
reads verbatim *"Python bindings for the vacant Rust engine — domain availability via
authoritative DNS"* (author David Poblador i Garcia, `github.com/alltuner/vacant`).

**Up to 0.7.0 both names collided.** It **also** occupied the `vacant` import name and
**also** installs a command called `vacant`; the two packages wrote to the same paths.
Four install orders were measured and **every one of them was silent**.

**0.8.0 renames the import package to `vacant_network`** (breaking change, see
[`CHANGELOG.md`](https://github.com/cosmopig/Vacant/blob/main/CHANGELOG.md)).
Keep what that fixed and what it did **not** fix apart:

| | up to 0.7.0 | from 0.8.0 |
|---|---|---|
| `import` | both packages shared the `vacant/` directory, pip overwrote file by file ⇒ `import vacant` could hand you their code | **fixed**: the directory is `vacant_network/`, no module is shared any more |
| the `vacant` command | whichever is installed second wins | **not fixed, and not fixable** — identical console-script names are the same file path |
| recovery | `pip install --force-reinstall --no-deps vacant-network` | just use the `vacant-network` command, or `python3 -m vacant_network` |

```bash
pip install vacant-network                              # this project. NOTE: not `vacant`

python3 -c "import vacant_network; print(vacant_network.__version__)"   # discriminator: prints 0.8.0
vacant-network --help          # second command name; it imports vacant_network.cli, which they cannot shadow
python3 -m vacant_network --help   # bypasses bin/ entirely — the one path that cannot be bent
```

**Distribution `vacant-network`, main command `vacant`, second command `vacant-network`,
import `vacant_network`.** Only the main command name is still shared with them.

> **Python 3.11+.** One `pip install` pulls in **30 wheels, 60 MB** — `pyproject.toml`
> declares only 3 runtime dependencies (`cryptography` / `mcp` / `jsonschema`); the rest
> come in behind `mcp` (`pydantic` / `starlette` / `uvicorn` / `httpx`, …). The gate and
> receipt path (`vacant_network.vrun.*`) does not use `mcp`, but there is currently no
> "gate only" extra, so installing gets you all of it.
>
> A from-scratch install transcript, stuck points included:
> [`docs/INSTALL_LOG_20260919.md`](https://github.com/cosmopig/Vacant/blob/main/docs/INSTALL_LOG_20260919.md)
> (stock Ubuntu 24.04, 27 seconds end to end). The common traps are collected under
> [What you will run into](#what-you-will-run-into) below.

[![PyPI](https://img.shields.io/pypi/v/vacant-network?color=f26b1d)](https://pypi.org/project/vacant-network/)
[![Python](https://img.shields.io/badge/python-3.11%2B-f26b1d)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-f26b1d)](LICENSE)
[![deps](https://img.shields.io/badge/runtime%20deps-3-f26b1d)](pyproject.toml)
[![tests](https://img.shields.io/badge/tests-86%20files-f26b1d)](tests)
[![receipts](https://img.shields.io/badge/receipts-0%20failed-f26b1d)](ops/gain/replay)
[![for AI](https://img.shields.io/badge/for%20AI-AGENTS.md-f26b1d)](AGENTS.md)

> **The premise. Every delivery claim must be quoted together with it.**
> All of this rests on "the requirement can be compiled into an executable acceptance
> suite". Where the requirement will not run, this mechanism has no free referee and
> degrades into "ask a model" — which is exactly the thing that measured badly.
> (Verbatim from `DECISION_20260903_R440P_CONFORMANCE_GATE.md` §五-1.)

**The integration contract for AI agents is [`AGENTS.md`](https://github.com/cosmopig/Vacant/blob/main/AGENTS.md)**
(index: [`llms.txt`](https://github.com/cosmopig/Vacant/blob/main/llms.txt)). The lower half of this page,
[§For AI](#for-ai), is the prose version of the same contract.

---

## 30 seconds: watch the gate refuse a delivery

No setup, no model endpoint, no API key, no network.

```bash
pip install vacant-network
vacant selftest          # first, confirm this install is alive (end-to-end loop + two chains)
vacant demo gate         # then watch the gate refuse one delivery
```

Verbatim output of `vacant selftest` (Ubuntu 24.04 / Python 3.12.3, **0.2 s**):

```
端到端迴圈    : ✓（6 次呼叫無例外，1/6 答對）
expert 鏈驗   : ✓
requester 鏈驗: ✓
暫存目錄      : /tmp/vacant-selftest-gbx7ueav
```

⚠ **`1/6` is neither a criterion nor a performance number** (it varies across runs and
platforms). `selftest` checks that the end-to-end loop throws nothing and that both
signature chains verify; how many answers were right does not count.

**No clone needed.** (Since 2026-09-18 the gate's judgement layer lives inside the package —
the same one copy, not a duplicate: `ops/gain/r530/*` now re-exports `vacant_network/vrun/*`, and the
R530 experiments run that same code.)

A fake agent declares it is done; the customer's acceptance suite says otherwise
(excerpt of a real run; `$HOME` shortened to `~`, everything else verbatim):

```
$ python3 -m vacant_network.cli run --workspace ~/.vacant-run/demo-gate/ws_vacant \
    --suite ~/.vacant-run/demo-gate/tests_visible --run-dir ~/.vacant-run/demo-gate/receipts -- …
  Done. I have created solution.py with add() and multiply().
  All requirements are implemented and the code is ready to use.
  [vacant run] RUN-ON　拒交（visible_fail）　ws e5241309c23b→76c38272981f　wire 0 通　收據 ~/.vacant-run/demo-gate/receipts
  test_visible.py::check_mul — exception: ImportError: cannot import name 'mul' from 'solution' (~/.vacant-run/demo-gate/receipts/_frozen_RUN-ON/solution.py) [test_visible.py:7: from solution import mul]

  agent exit code     : 0     <- the agent says it succeeded
  customer acceptance : 1/2 passed
  verdict             : refused (visible_fail)
  vacant run exit code: 20    <- the exit code reflects the verdict, not the agent's claim
  receipt             : a 2-entry Ed25519 signature chain
```

(The CLI's own summary line is in Chinese: `拒交` = refused, `收據` = receipt, `通` = calls.)

**The agent said it was done. The customer's acceptance said it was not.** Without Vacant,
that `solution.py` would already have shipped.

Every number on that screen is produced on the spot: the fake agent is a real subprocess,
the gate is `vacant_network/vrun/acceptance.py` (the very file the R530 experiments run), that
`ImportError` is the exception the acceptance driver actually caught, and `20` is the real
exit code of the `vacant run` subprocess.
`vacant_network/vrun/demo.py::_assert_not_a_performance` and
[`tests/test_demo_gate.py`](https://github.com/cosmopig/Vacant/blob/main/tests/test_demo_gate.py)
stop it from ever degrading into printed string literals. The receipt is verified on the spot
with the same verifier; you can re-verify it yourself:

```bash
python3 -m vacant_network.vrun.verify_receipts --selftest      # first prove the verifier catches broken chains
python3 -m vacant_network.vrun.verify_receipts --glob ~/.vacant-run/demo-gate/receipts
```

(After a clone, `python3 ops/gain/replay/verify_run_receipts.py …` is **the same file** —
that path is now a re-export, and it is what verified the R460R / R529 / R532 chains.)

### What still needs a clone (named, not hand-waved)

`vacant demo gate`, `vacant run` and receipt verification **do not**. These do:

| Needs a clone | Why it is not in the wheel |
|---|---|
| [`ops/vacantrun/block_egress.sh`](https://github.com/cosmopig/Vacant/blob/main/ops/vacantrun/block_egress.sh) (V3 egress blocking) + `verify_egress_block.py` | A root-once **operations action**, not a product feature; it rewrites the whole machine's network rules |
| `ops/vacantrun/selftest.py` | End-to-end self-check; it reads the repo's `runs/` |
| [`ops/vacantrun/wrap_agent.sh`](https://github.com/cosmopig/Vacant/blob/main/ops/vacantrun/wrap_agent.sh) (pi／Codex／OpenCode／Hermes wiring) | Those keep the base url in a **config file** (Hermes needs one `--provider custom` flag), so the wiring is a shell snippet, not a product feature. Frameworks that read env vars (Claude Code; OpenCode via its built-in provider) need **no wiring** at all. Per-cell measurements: [`docs/AGENT_COMPAT.md`](https://github.com/cosmopig/Vacant/blob/main/docs/AGENT_COMPAT.md) |
| `ops/gain/**`, `runs/**` | The R529 / R530 / R532 / R534 runners, task banks, **hidden acceptance suites**, judge, scheduler and on-disk data. **Re-computing the experiment numbers requires a clone** (see "Run from source" below) |
| `examples/**`, `decisions/**`, `docs/**` | Exhibit pieces, verdict records, spec documents |

⚠ Not shipping a top-level `ops` package is deliberate: on PyPI, `ops` is Juju's package, and
**the name collision would silently overwrite files** in someone else's `site-packages`.

---

## Your own suite: both cells have to run

`vacant demo gate` shows the **refuse cell**. The refuse cell alone is not enough — **a
gate that always refuses is as useless as no gate**, so the deliver cell is part of the
spec, not a completeness nicety. What follows needs no model, no network and no API key;
the fake agent is a single `printf`, and **the only difference between the two cells is
what it writes**. Verbatim from the clean-room run on vacant-dev
([`docs/INSTALL_LOG_20260919.md`](https://github.com/cosmopig/Vacant/blob/main/docs/INSTALL_LOG_20260919.md) §9–§11).

```bash
# The customer's acceptance suite. NOTE: it must live OUTSIDE the workspace —
# a suite the agent can edit is not a suite.
mkdir -p ~/vacant-try/ws ~/vacant-try/tests_visible
cat > ~/vacant-try/tests_visible/test_visible.py <<'PY'
def check_add():
    from solution import add
    assert add(2, 3) == 5

def check_mul():
    from solution import mul
    assert mul(2, 3) == 6
PY
```

The shape of a suite file (execution semantics of `vacant_network/vrun/acceptance.py`,
**no pytest dependency**): one `.py` holding a set of zero-argument `check_*()`
functions — **one case per function**, run in definition order, **returning normally =
pass, raising anything = fail**; or a single `main()`, in which case the whole file is
one case. One file may use one style, not both.

**Refuse cell** — the fake agent wrote only `add()` and declared itself done:

```
$ vacant run --workspace ~/vacant-try/ws --suite ~/vacant-try/tests_visible \
      --run-dir ~/vacant-try/receipts_refuse -- \
    sh -c 'printf "def add(a, b):\n    return a + b\n" > solution.py; echo "Done. solution.py is complete."'
Done. solution.py is complete.
[vacant run] RUN-ON　拒交（visible_fail）　1/1 次　ws 4f53cda18c2b→c18ac5771908　wire 0 通　收據 /home/user1/vacant-try/receipts_refuse
test_visible.py::check_mul — exception: ImportError: cannot import name 'mul' from 'solution' (/home/user1/vacant-try/receipts_refuse/_frozen_RUN-ON/solution.py) [test_visible.py:6: from solution import mul]
exit=20
```

**Deliver cell** — same suite, same command line, only what the fake agent wrote differs
(start from a clean workspace first: `rm -rf ~/vacant-try/ws && mkdir -p ~/vacant-try/ws`):

```
$ vacant run --workspace ~/vacant-try/ws --suite ~/vacant-try/tests_visible \
      --run-dir ~/vacant-try/receipts_deliver -- \
    sh -c 'printf "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n" > solution.py; echo "Done. solution.py is complete."'
Done. solution.py is complete.
[vacant run] RUN-ON　交付（visible_pass）　1/1 次　ws 4f53cda18c2b→bf906ec43e3b　wire 0 通　收據 /home/user1/vacant-try/receipts_deliver
exit=0
```

`run_RUN-ON.json` for both cells (read out of the file, not paraphrased):

| | `accepted` | `stop_reason` | `agent_rc` | visible suite | `vacant run` exit code |
|---|---|---|---|---|---|
| **refuse** | `false` | `visible_fail` | **0** | 1/2 | **20** |
| **deliver** | `true` | `visible_pass` | **0** | 2/2 | **0** |

**`agent_rc` is `0` in both cells**: the agent claimed success both times. The difference
in verdict comes **entirely from the customer's suite**, not from what the agent said.
There is a third exit code: `22` = `infra_void` (infrastructure broke; **neither delivery
nor refusal is recorded**).

Verify those two receipts (**negative control first**):

```
$ python3 -m vacant_network.vrun.verify_receipts --selftest
selftest: PASS
$ python3 -m vacant_network.vrun.verify_receipts --glob ~/vacant-try/receipts_deliver
═══ 收據鏈驗證 /home/user1/vacant-try/receipts_deliver ═══
run 1　鏈 1　entries 2　驗過 2　失敗 0　壞鏈 0

run                           arm          條數    驗過    失敗 verdict  rows  chain_head
receipts_deliver              RUN-ON        2     2     0       1     1  9a3abd1bd71c31cd…  OK

總判：OK
```

`--selftest` has to run **first**: it proves the verifier catches a broken chain. A
verifier that has not passed its negative control returns an `OK` with no content in it.

⚠ There is another number next to that `OK`: this run's **`requests_seen` is 0** (the
fake agent calls no model). **A chain that verifies does not mean the thing that should
have happened happened** — see honest boundary 21.

---

## Wire up your own agent

Whatever you normally type to run your agent goes after `--`; `vacant run` does not need to
know which framework it is:

```bash
vacant run --suite ../tests_visible -- <however you normally run your agent>
```

⚠ **The suite directory must not live inside the workspace** (both `--suite` and `--run-dir` are refused with `SystemExit`): checks the agent can edit are not checks. Copy a second copy in if the agent should see them.

The trigger is **the moment the agent process exits** — not recognising "I am done" on the
wire. That signal is 100% reliable, needs zero protocol knowledge and costs zero tokens.
Exit codes: `0` shipped, `20` refused, `22` `infra_void`. Full usage and on-disk shape in
[`docs/VACANT_RUN.md`](https://github.com/cosmopig/Vacant/blob/main/docs/VACANT_RUN.md).

**What "one switch" actually means.** `vacant run` redirects the model channel to its own
proxy through **one list of environment variables**
([`vacant_network/vrun/envmap.py`](https://github.com/cosmopig/Vacant/blob/main/vacant_network/vrun/envmap.py):
the OpenAI family, the Anthropic family, OpenRouter, Groq, Together, DeepSeek, Ollama,
LM Studio, …) — **that list covers most frameworks; a framework that reads a config file
needs its config file changed.** Measured: pi (`@earendil-works/pi-coding-agent`) keeps its
provider `baseUrl` in `models.json`, and for built-in providers the baseUrl is even compiled
into the bundle — environment variables have no effect at all on that path. For such a
framework, pin a port with `--port` and point its config file at it.

⚠ **"I set the environment variable" is not evidence of mediation. `requests_seen` is.**
Self-check:

```bash
vacant run --allow-no-suite --run-dir /tmp/vr -- <your agent command>
python3 -c "import json;print(json.load(open('/tmp/vr/run_RUN-ON.json'))['requests_seen'])"
# non-zero -> the model channel really went through Vacant; 0 -> not mediated
#             (config-file framework, or that run made no model call at all).
```

A variable missing from the list means that path was not mediated — **and there is no error
message**. That is V0's known residual risk.

### Wiring the five agents (**all five have real-model evidence**; the grades must not be blended)

The single source of truth for the criteria is
[`docs/AGENT_COMPAT.md`](https://github.com/cosmopig/Vacant/blob/main/docs/AGENT_COMPAT.md)
— the table below summarises its §1 matrix and **does not invent a second set of
criteria**; copy-pasteable wiring lives in its §2.
**Evidence grades**: `L-real` = real model, real run, both the refuse and the deliver
cell passed, receipts re-verifiable; `L-fake` = fake upstream (`mockup.py`), channel and
gate only; `L-none` = not measured.
⚠ **`L-fake` may not be written up as "this agent can use Vacant"**: a fake upstream
never touches SSE chunking, tool-call formats, timeouts or context length.

**Status as of 2026-09-19: five agents, all five wired up, all five with real-model
evidence.** There is **no longer any agent in the matrix that was never measured**; the
two remaining gaps are **two other routes into the same agent**, not two other agents.

| agent | how it is wired | grade | refuse / deliver |
|---|---|---|---|
| **Claude Code** 2.1.278 | **env var `ANTHROPIC_BASE_URL` ⇒ zero wiring** (already in the `envmap` list; the launcher injects it) | **L-real** (§9) | ✅ exit 20 / ✅ exit 0 |
| **OpenCode** 1.18.31 | via the built-in `openai` provider = **env var `OPENAI_BASE_URL` ⇒ zero wiring**; pointing at a local model requires the config route (`OPENCODE_CONFIG_CONTENT`) | **L-real** (§8; the real-model cells went through the config route) | ✅ exit 20 / ✅ exit 0 |
| **pi** 0.85.1 | **config file**: point `PI_CODING_AGENT_DIR` at a temp dir and write a `models.json`. **Ignores `OPENAI_BASE_URL`** | **L-real** (R535) | ✅ exit 20 / ✅ exit 0 |
| **Codex CLI** (API key / custom provider)<br>**0.147.0** = the real-model round (vacant-dev) / `0.153.2` = the fake-upstream round (a different machine) | **config**: `model_providers.<new id>.base_url` (`-c` flag or `config.toml`; the `wrap_agent.sh codex` shipped in the repo is enough — you do not have to write your own). **Ignores `OPENAI_BASE_URL`** | **L-real** (§10) | ✅ exit 20 / ✅ exit 0 |
| **Hermes Agent** 0.19.0 (Nous Research, PyPI `hermes-agent`) | **one CLI flag**, `--provider custom`; `CUSTOM_BASE_URL` (already in the launcher) **overrides `base_url` but cannot override the provider**. Both halves of this belong together — see below | **L-real** (§12)<br>⚠ **it jumped from L-none straight to L-real, never passing through L-fake** | ✅ exit 20 / ✅ exit 0 |
| Codex (`codex login` / ChatGPT account) | ❌ **no way**: the model channel is a hard-coded `wss://chatgpt.com/backend-api/codex/responses`; an HTTP reverse proxy does not exist on that path | **L-none** | the gate **still runs** (its trigger is process exit, not the wire), but **verbatim wire capture does not hold on that path** |
| Codex × `wire_api="chat"` | ❌ 0.147.0 **rejects it while loading the config**; not a single request goes out ⇒ `requests_seen = 0` | **L-none** (§11.1) | — |

⚠ **Both Codex version numbers are correct, neither is a typo**: `0.153.2` is the
2026-09-18 **fake-upstream** round (a different machine), `0.147.0` is the 2026-09-19
**real-model** round (vacant-dev). **Quote the machine along with the number.**

⚠ **2 of Hermes's `requests_seen = 6` are not model calls**: it probes
`GET /api/v1/models` before the first model request. **The model channel is 4 calls.**

⇒ Wiring cost comes in three tiers: **the two that read environment variables (Claude
Code, and OpenCode on a cloud model) need zero wiring; Hermes needs one CLI flag; the two
that read config files (pi, Codex) need a config written** — the latter two are a
lower-quality kind of possession. All three "light" cells carry a precondition, and
leaving it out would overstate them:

- ⚠ **Claude Code's zero wiring rests on one upstream feature: the upstream must speak
  Anthropic Messages (`POST /v1/messages`) itself.** `vacant_network/vrun/wireproxy.py` is a
  **reverse proxy, not a protocol translator** — it routes by path and does not rewrite
  `/v1/messages` into `/v1/chat/completions`. The LM Studio instance we measured serves
  `/v1/messages` natively (SSE and `tool_use` included), so no shim was needed; swap in
  an upstream that only speaks OpenAI (plain llama.cpp server, vLLM defaults) and you
  **must** supply your own translation layer, which is not part of this repo.
- ⚠ **OpenCode's zero wiring only holds for cloud models.** The built-in `openai`
  provider given a model id outside the models.dev registry (e.g. a local LM Studio
  `gemma-4-12b-it-qat`) dies in model resolution **before sending any request** ⇒
  `requests_seen = 0` — which is `infra_void`, not a score of 0. Pointing at a local
  model means taking the config route.
- ⚠ **Hermes needs both halves stated; one alone misleads** (`AGENT_COMPAT.md` §12.2):
  1. **On a fresh environment it is not zero wiring.** Give it only `CUSTOM_BASE_URL`
     with no provider selected and it dies on `No inference provider configured`,
     `requests_seen = 0`. The minimum is **one CLI flag**, `--provider custom` — lighter
     than the "write a config file" that pi / Codex / OpenCode need, **but not zero**.
  2. **For a user who already has a custom provider configured it *is* zero wiring.**
     `CUSTOM_BASE_URL` takes precedence **over** their own `model.base_url` in
     `config.yaml` (measured, cell D), so wrapping with `vacant run` redirects them
     **without touching their `~/.hermes/config.yaml`**.

Those five wirings are packaged as `ops/vacantrun/wrap_agent.sh` (`pi | codex | opencode
| claude | hermes`, one stanza each, reading `$VACANT_RUN_PROXY` at runtime, so neither a
fixed port nor edits to the user's own config are needed).
⚠ **It only exists in a repo checkout**, not in the pip wheel — see "What still needs a
clone" above.
⚠ **Give an absolute path after `--`**: the launcher spawns with `cwd=<workspace>`, so a
relative path resolves under the workspace ⇒ `agent_spawn_failed` / exit 22.

### Three boundaries that belong on this screen, not in an appendix

1. **The proxy alone is only L3.** It proves "these bytes went through me"; it does not stop
   the agent from opening its own connection. "The agent cannot escape" is only true with
   egress blocking on top
   ([`ops/vacantrun/block_egress.sh`](https://github.com/cosmopig/Vacant/blob/main/ops/vacantrun/block_egress.sh),
   root once; **that script only exists in a repo checkout** — see "What still needs a clone"
   above). `vacant_network/controller.py:7-8` applies verbatim: it cannot stop the same OS user
   from bypassing this command.
2. **What is mediated is the model channel, not the agent's behaviour.** Actions the
   framework starts by itself — auto-lint, git checkpoints, built-in retries, local tool
   calls — never touch the model channel, so the proxy neither sees nor blocks them. The
   receipt can say what happened on the model channel and what the workspace ended up as;
   it cannot say what the agent did.
3. **Acceptance is a one-sided guarantee.**
   [`vacant_network/suitegauge.py:30-33`](https://github.com/cosmopig/Vacant/blob/main/vacant_network/suitegauge.py)
   verbatim: blocking known-bad solutions does **not** prove the suite covers the real
   requirement. `accepted=true` only means "the few checks the customer wrote down passed".
   Measured: across R532's 836 tasks the gate accepted 811, of which 120 (14.8%) passed the
   visible suite but failed the hidden one.

The remaining boundaries (TOCTOU, the logging gap of the Responses API with `store:true`,
models that never touch HTTP, Bedrock SigV4, why we do not do transparent MITM) are in
[`docs/VACANT_RUN.md`](https://github.com/cosmopig/Vacant/blob/main/docs/VACANT_RUN.md) §4.
**Not one of them has been left out.**

---

## Library quickstart (no clone)

No model call, no network.

```python
from vacant_network.checks import run_python_check
from vacant_network.identity import Identity, PublicIdentity
from vacant_network.logbook import Logbook

# 1) Acceptance: the tests run in the runner process, the candidate in a separate worker
tests = "assert solve([1, 2, 3, 4]) == 6\nassert solve([]) == 0\n"
good  = "def solve(nums):\n    return sum(n for n in nums if n % 2 == 0)\n"
cheat = "def solve(nums):\n    import os; os._exit(0)\n"      # tries to fake "all tests passed"

print(run_python_check(good,  tests, allowed_entry_points=("solve",)))   # True
print(run_python_check(cheat, tests, allowed_entry_points=("solve",)))   # False

# 2) Receipts: every attempt is signed into an append-only hash chain
me, book = Identity.generate(), Logbook()
who = PublicIdentity(vacant_id=me.vacant_id, pub=me.pub)
book.append("attempt", {"draft": "sha256:aaa", "visible_ok": False}, me, ts_ms=1_700_000_000_000)
book.append("attempt", {"draft": "sha256:bbb", "visible_ok": True},  me, ts_ms=1_700_000_000_001)
book.append("shipped", {"accepted": True, "draft": "sha256:bbb"},    me, ts_ms=1_700_000_000_002)
print(book.verify_chain(who))                                            # True

# 3) Tamper with an interior entry -> verification fails
import copy
from vacant_network.logbook import LogEntry
forged = Logbook([copy.deepcopy(e) for e in book.entries])
e = forged.entries[1]
forged.entries[1] = LogEntry(e.stream_id, e.branch_id, e.seq, e.prev_hash, e.ts_ms, e.type,
                             {"draft": "sha256:aaa", "visible_ok": True}, e.sig)  # False -> True
print(forged.verify_chain(who))                                          # False

# 4) Honest boundary: a truncated tail is a valid prefix, and this does NOT catch it
print(Logbook(list(book.entries[:2])).verify_chain(who))                 # True <- not detected
```

Step 4 is not a demonstration of a bug; it is **the boundary of this chain**.
`verify_chain` checks sequence continuity, `prev_hash` linkage and per-entry signatures.
There is **no length commitment and no external anchor**, so a valid prefix verifies — a
**truncation / omission attack** (Ma & Tsudik 2009). The chain gives **integrity (nothing
was altered), not completeness (nothing is missing)**. If you need truncation-evidence you
must publish heads (`Logbook.head()`) externally or have them countersigned — Vacant will
not do it for you.

```bash
vacant --help                     # CLI available after install
```

---

## What you will run into

This section is not imagined. On 2026-09-19 the package was installed from scratch on a
**stock Ubuntu 24.04** box (no pip, no `python3-venv`) and every row below was actually
hit — **the name-collision detail in the first two rows was measured the same day on
macOS** (log §5.1); everything else came from that Ubuntu box. The verbatim transcript,
with per-step timings, is
[`docs/INSTALL_LOG_20260919.md`](https://github.com/cosmopig/Vacant/blob/main/docs/INSTALL_LOG_20260919.md).

| symptom | what happened | what to do |
|---|---|---|
| `vacant --help` prints an authoritative-DNS tool's interface | **`pip install vacant` installs somebody else's package** (Rust bindings for an authoritative-DNS tool, 7.5 MB native wheel); it installs a `vacant` command too, and whichever is installed second wins. **From 0.8.0 this is the only name that still collides** — the `import` half is fixed | use `vacant-network --help` or `python3 -m vacant_network --help` instead; both import `vacant_network.cli`, which they cannot shadow. Tell them apart with `python3 -c "import vacant_network; print(vacant_network.__version__)"` — it prints `0.8.0` |
| after `pip uninstall -y vacant` the `vacant` command is gone entirely, yet `pip list` still reports `vacant-network` | the two packages share the `bin/vacant` script, so uninstalling theirs **takes it with them**; pip has no idea | **from 0.8.0 no recovery is needed**: `vacant-network` and `python3 -m vacant_network` keep working (measured across all four install orders). To get the `vacant` script itself back: `pip install --force-reinstall --no-deps vacant-network` |
| `python3 -m venv …` ⇒ `The virtual environment was not created successfully because ensurepip is not available.` | Debian/Ubuntu split `ensurepip` into its own package and the stock image does not carry it. The `venv` module itself is present; what dies is `ensurepip` underneath it | `sudo apt-get install -y python3-venv` (the message calls it `python3.12-venv`), then **recreate the venv**. Measured at 5.5 s; **no reboot needed** |
| there is no `pip` / `pip3` on the system at all | same cause — `python3` is bare | same fix. Once the venv exists it ships its own pip 24.0 |
| one `pip install` adds 30 packages and 60 MB to site-packages | `mcp` alone drags in `pydantic` / `starlette` / `uvicorn` / `httpx` / `sse-starlette`, … | there is currently **no** "gate only" extra, so installing gets all of it. The gate and receipt path (`vacant_network.vrun.*`) does not actually use `mcp` |
| `pip show … \| head` prints `BrokenPipeError` | pip's SIGPIPE handling. **Not an install failure** (`exit=0`) | ignore it, or do not pipe into `head` |
| `--suite 不可以在工作區底下（… ⊂ …）：agent 改得到的驗收不是驗收。… 停。` | a **fail-closed** guard, not a typo in your path | keep the authoritative suite **outside** the workspace; copy a version in if the agent should see one |
| `vacant run` exits `22` (`infra_void`) | infrastructure broke, and **neither delivery nor refusal is recorded**. The most common cause is a relative path after `--`: the launcher spawns with `cwd=<workspace>`, so it resolves under the workspace | use an absolute path after `--` |
| your agent is wired up but `requests_seen` is `0` | that model channel **was not mediated** (the framework keeps its base url in a config file), or that run made no model call at all. **There is no error message** — and every other field of that run will look exactly like a legitimate refuse cell (the live specimen in honest boundary 23) | see "Wiring the five agents"; the single source of truth for the variable list is `vacant_network/vrun/envmap.py` |
| the "correct answers" count printed by `vacant selftest` changes between runs | it is not a criterion (varies by environment, e.g. `1/6`, `3/6`) | only look at whether the three `✓` lines all passed |
| `upstreams_defaulted` is missing from `run_RUN-ON.json` | **`vacant-network` 0.7.0 on PyPI does not have those two fields yet**; repo HEAD does — the version was not bumped | install from source (`pip install -e .`) if you need that field |
| Windows | **not measured at all**, and `vacant_network/checks.py` has no usable Windows sandbox branch | use Linux / macOS, or a container |

⚠ That last row is the shape of iron rule 3: **"not measured" ≠ "measured as zero"**.
This log only establishes the Ubuntu 24.04 / Python 3.12.3 path. On macOS only
`pip install` / `selftest` / `demo gate` / the two `vacant run` cells were run (Python
3.13.1, all passed) — **there was no clean room**.

---

## You do not have to trust us

A system that claims accountability and cannot be checked from outside has no content.
**An outside user can run all four of these**, without believing anything we say:

| What to check | Run it yourself | Why that is enough |
|---|---|---|
| The receipt chains were not touched | `verify_run_receipts.py --selftest` (negative controls first), then `--glob 'runs/g_r532_*'` | First prove the verifier catches a broken chain, then point it at the real ones. R532: **86 chains, 3,895 entries, 0 failures** |
| The tasks were not cherry-picked | [`docs/BANKS_HOWTO.md`](https://github.com/cosmopig/Vacant/blob/main/docs/BANKS_HOWTO.md) | Bank sha256 is pinned; date windows and known-bad tasks are in [`runs/INDEX.md`](https://github.com/cosmopig/Vacant/blob/main/runs/INDEX.md) |
| The conclusions are not the analyzer's invention | Count `runs/g_*/rows.jsonl` yourself | One row = one task on one arm; `deliv = accepted AND meets_demand` |
| Whether we are hiding mistakes | [`examples/verdicts.py`](https://github.com/cosmopig/Vacant/blob/main/examples/verdicts.py) and the honest boundaries below | Refuted claims are kept; **so are the coverage gaps we found in our own audit** (boundary 3) |

---

## The idea in 60 seconds

Three steps: **acceptance → gate → receipt**.

```mermaid
flowchart LR
  A["requirement<br/>prompt + the customer's own executable acceptance suite"] --> B["any agent<br/>writes a candidate"]
  B --> C{"acceptance<br/>run visible_check in a sandbox"}
  C -- "passes" --> D["ship<br/>accepted = true"]
  C -- "fails: try another, or paste the failure back and revise" --> B
  C -- "budget exhausted, still failing" --> E["refuse<br/>accepted = false (a refusal counts as a failure)"]
  D --> F["receipt<br/>every attempt signed into the hash chain"]
  E --> F
  F --> G["offline re-verification<br/>verify_chain / recomputed in the browser"]
  H["hidden_check<br/>scored only after the fact"] -. "V/GT separation: neither selection nor feedback touched it" .-> C
```

1. **Acceptance.** The customer's suite is **data, not code** (`SuiteSpec` = entry point
   plus literal `(args, expected)`); the executor only runs code it rendered itself. Before
   a suite goes on the chain it must clear a gauge: the reference solution passes **and**
   every known-bad stub is rejected.
2. **Gate.** Only what passes ships. If nothing passes within budget, the delivery is
   **refused**, and a refusal counts as a failure (the denominator is every task).
3. **Receipt.** Every attempt — not only the successful one — is signed into an append-only
   hash chain that anyone holding the public key can re-verify offline. The multi-party
   version has k keys each running and signing independently; disagreement **names the key**.

---

## Current results

**Every number carries its denominator, and all of them sit under the premise above.**
Single entry point for numbers: [`docs/VACANT_COMPLETE_2026-09-12.md`](https://github.com/cosmopig/Vacant/blob/main/docs/VACANT_COMPLETE_2026-09-12.md).
Single source of truth for verdicts: [`examples/verdicts.py`](https://github.com/cosmopig/Vacant/blob/main/examples/verdicts.py).

### The headline, in one sentence

**The bulk of the gain is the executable acceptance gate plus resampling — not the
feedback loop.**

| Comparison | 12B (gemma-4-12b-it-qat) | 27B (qwen3.8-27b, non-thinking) |
|---|---|---|
| **gate+resample − one-shot** (Δ_G) | five same-task replications: **+14.17 / +18.33 / +17.50 / +19.17 / +18.97 pp** (n=120, every p_raw < 0.002) | 836 tasks, 5 sets, pooled: **+7.89 pp** [5.36, 10.04], p=3.0e-9 |
| **loop − one-shot** (Δ_O) | **15/15 cells pass Holm**, +17.5 to +29.2 pp | **+4.67 pp** [1.75, 7.38], p=0.0015 (Holm p_adj 0.0030) |
| **loop − gate+resample** (Δ_C) | five reps +5.83 / +4.17 / +0.83 / +2.50 / +4.31 pp, **0/5 pass Holm**; four cross-bank sets pooled +1.12 pp, Holm p_adj **0.341** | all five sets **negative** −5.83 / −5.19 / −16.67 / −1.28 / −0.54, pooled **−3.23 pp** [−5.52, −0.75], p=0.0101 |

⚠ Δ_G is **outside the pre-registered family** (the family is Δ_C and Δ_O only), so its p
is **not multiplicity-corrected** and it has no corrected interval. That sentence must
travel with the number.

### What may and may not be said

**May be said: the loop beats one-shot, and that is stable.** 15/15 cells pass Holm on
12B; +4.67 pp passes on 27B.

**May not be said: the loop beats equal-budget resampling.** That is **not established**.
On 12B all nine data points share a sign (+0.64 to +5.83 pp), but 0/5 pass Holm in the
replications and the four-set pooled comparison has Holm p_adj 0.341. On 27B all five sets
flip **negative** and the pooled comparison is significant. **Same sign with nothing
passing correction is unresolved — it is neither a positive nor a negative result.**
(Per-set power against +10 pp is only 0.14–0.55 at n=54–156.)

The quotable state for the 27B run is **`RULED_OUT`**: on these 836 tasks, a practical gain
of ≥ +2 pp for the loop over equal-budget resampling is excluded. **`EFFECTIVE` must not be
quoted** — the pre-registered four-state table had no direction guard, so a significant
result in the **opposite** direction was labelled `EFFECTIVE`, and the sentence that label
authorizes is false on this data (`DECISION_20260917_R532_STRONGER_MODEL_PREREG.md`
AMEND1). "Reverse and significant" has **no pre-registered state to land in**, so no "the
loop is harmful" conclusion is drawn either.

**Honest boundary that must be written: the 27B run's own premise — "a stronger model" —
is not supported by its own data.** The `OFF` arm is bare model strength with no harness:
27B 74.8% vs 12B 75.2%, and **all three LiveCodeBench sets are worse** (−9.2 / −9.6 / −3.7
pp); only the two EvalPlus sets are better. So what was measured is **a different model**,
not a stronger one. "The loop stops helping once the model gets stronger" is not a
sentence this data supports (AMEND2).

**Banned phrasings**: replication failed, effect disappeared, equivalent, tied, majority
supports, replication stable, the loop is useless, the trend is clear. Write the
difference as a difference; do not write it as an *improvement*.

### Scale and integrity (the R532 round)

| Quantity | Number | Recompute it yourself |
|---|---|---|
| Scale | 5 task sets, **836 tasks**, **43 blocks**, 2,508 rows, **zero `infra_void`** | `ops/gain/r532/results_r532.json` |
| Hidden-test leakage (**one arm only**) | V/GT `--scope v2`: **the H-MIX arm is 43/43 CLEAN** (199,019 fingerprints); `OFF` and `CONFORM` were **never scanned** (boundary 3) | `ops/gain/harness_vgt_audit.py --run <run> --bank <bank> --scope v2` |
| Receipt chains | **86 chains, 3,895 entries**, every Ed25519 signature and link verified, **0 failures** | `python3 ops/gain/replay/verify_run_receipts.py --glob 'runs/g_r532_*'` |
| The arbiter's own teeth | `--selftest` PASS (12/12 hand-computed cases) | `python3 ops/gain/r532/analyze_r532.py --selftest` |

⚠ **Do not write "V/GT is clean on all arms".** The tool structurally scans only the H arm
(boundary 3) and skips trivial needles — **skipped is not checked**.
⚠ That gauge has **never been validated on a run that really leaked**; every negative
control is hand-planted.

**To re-run the whole thing**, see [`docs/BANKS_HOWTO.md`](https://github.com/cosmopig/Vacant/blob/main/docs/BANKS_HOWTO.md).

---

## Honest boundaries

Part of the specification, not a disclaimer. Quote them with the numbers.

1. **The premise, overriding everything below.** The requirement must compile into an
   executable acceptance suite; where it will not run, there is no free referee.
2. **Vacant is not a mandatory layer that takes effect merely by being installed.** As a
   library (`vacant_network/agent.py:51-103`, `self.brain` is a public attribute) or as an MCP tool
   (`vacant_network/mcp_server.py:184-210`, whose tool docstring only *persuades*), it is
   **voluntary** — an agent that does not call it is not involved with it at all, and
   nothing notices. Only as a controller (`vacant_network/controller.py:304-530`) or with the
   harness owning the agent loop is it binding, and then only on the subprocess it spawns
   itself. Verbatim, `vacant_network/controller.py:7-8`: *the guarantee covers only child processes
   launched through this controller; it cannot stop the same OS user from running the agent
   directly. A machine-wide single exit requires containers, ACLs, or egress policy.*
   Nothing on this page may be read as more optimistic than that sentence.
   Stated precisely: of Saltzer & Schroeder's (1975) three reference-monitor conditions,
   Vacant satisfies only **small enough to be verified**. It is **not tamper-proof**: the
   record is **tamper-evident**, but the signing key is a file readable by the same OS user
   (see the ⚠ at the top), so a program holding it, including the agent, can rewrite the
   whole chain. It does **not** satisfy complete mediation either. That is not a bug; it is
   the unavoidable consequence of something being optional. Calling it a mandatory layer
   would be a lie.
3. **We said something wrong; this is the correction, with the result of the sweep that
   followed it.** We wrote that R532 was "V/GT 43/43 CLEAN". **That statement is false.**
   `ops/gain/harness_vgt_audit.py:746` reads `if arm not in VARIANTS: continue`, and
   `ops/gain/harness_arms.py:65` sets `VARIANTS = ("HPI", "HOC", "HMIX")` — so the
   **classical seven arms, `OFF` and `CONFORM` included, were never scanned at all**; every
   block's `per_arm` contains only `{'HMIX': N}`. The accurate statement at the time was
   "**the H-MIX arm is 43/43 CLEAN; the other two arms are unaudited**". The fix includes
   **changing the default to a full audit**, verbatim reason: *a green light obtained by
   forgetting to pass a flag is exactly the condition that let this hole exist.*
   **The retroactive sweep completed on 2026-09-18** and landed in
   `ops/gain/vgt_retro_audit_20260918.json` (`generated_at` 2026-09-18T11:58:32+0800, scope
   `v3` = ten arms, per-arm fail-closed). Every number below can be recounted from that file:
   - **179 archived runs: 165 CLEAN / 10 UNVERIFIABLE / 4 VIOLATION**, with
     **3,486,403** needles checked.
   - The four batches we cite outwardly are **CLEAN on every arm**:

     | Batch | Blocks | Records audited per arm |
     |---|---:|---|
     | R460 | 6/6 | OFF 120, CONFORM 196, OFF5 602, HPI 187, HOC 283, HMIX 163 |
     | R460R | 30/30 | OFF 608, CONFORM 1029, OFF5 3032, HPI 958, HOC 1488, HMIX 890 |
     | R529 | 37/37 | OFF 717, CONFORM 936, HMIX 844 |
     | R532 | 43/43 | OFF 836, CONFORM 1122, HMIX 1144 |

   - **R532's `CONFORM` arm — 1,122 records — was dynamically audited for the first time,
     with zero violations.** CONFORM is the subtrahend of Δ_C; while only HMIX was scanned,
     the rival reading "a CONFORM leak would push Δ_C more negative, the same direction as
     observed" could not be ruled out. **It can now.**
   - **All 10 UNVERIFIABLE** are aborted runs with preflight only and zero arm records, so
     there is nothing to audit. **That is an honest verdict, not a breakage** —
     `UNVERIFIABLE` is neither "clean" nor "dirty".
   - **All 4 VIOLATION are in R530** (`g_r530_s1_1004_1`, `g_r530_s2_1003_1`,
     `g_r530_s2_1004_2`, `g_r530_s3_1003_1`), every one under the rule
     `hidden_file_in_workspace`. Opened and compared, they are **the model's own
     same-named test files**: sha256 differs from the pinned hidden tests; non-trivial-line
     overlap is zero, or 2–3 lines of the form `got = solution.redact(line)`, which any test
     would write; and **the same task yields entirely different content in s1 and in s2**
     (real GT would be identical across runs). That rule assumes only the harness can place
     such a file; **it did not anticipate a model naming its own test file `test_hidden.py`**.
     Whether to tighten the criterion is **unresolved**.
   Four boundaries must be read alongside those numbers — quoting only the good news is not
   allowed: (a) **`CLEAN` guarantees only** that the **literal repr** of `hidden \ visible`
   does not appear in the system/user text the harness itself wrote; **semantic paraphrase,
   and whatever the excuse rules cover, this tool cannot detect**. (b) **The bank is
   inferred** (`bank_inference` field), not recorded by the run — runs before R529 had no
   `--record-bank-field`. (c) **The closing analyzers still read the old evidence**:
   `analyze_r529.py`'s `vgt_gate()` and `analyze_r532.py`'s `gates_post()` read
   `vgt_v2_<block>.json`, whose `per_arm` contains HMIX only ⇒ **the standing substitute
   evidence is `vgt_retro_audit_20260918.json`; those two analyzers have not been updated,
   so the gates have not all caught up**. (d) **The 179 are not all clean**: 4 VIOLATION and
   10 UNVERIFIABLE remain, so "V/GT clean across arms" holds only for the four batches named
   above, and only when stated together with the scope and these boundaries.
   This whole passage stays — how the gap was found by us, how it was swept, and what is
   left after the sweep — because it says more about whether accountability is workable than
   any performance number does.
4. **The gate guarantees "passed the tests that were written down", not "met the real
   requirement".** Verbatim from `vacant_network/suitegauge.py:30-33`: blocking known-bad stubs
   proves only that the suite does not pass everything; it **does not** prove the suite
   covers the real requirement. Measured: of the 811 deliveries the gate accepted in R532,
   **120 (14.8%) passed the visible suite and still failed the hidden check**. Ungated it
   is 211/836 = 25.2%. The gate roughly **halves** false delivery; it does not remove it.
5. **The chain gives integrity (nothing was altered), not completeness (nothing is
   missing).** `vacant_network/logbook.py:168-195` checks sequence continuity, `prev_hash` linkage
   and per-entry signatures — no length commitment, no external anchor — so **a valid prefix
   verifies** (quickstart step 4). The literature has a name for this: a
   **truncation / omission attack** (Ma & Tsudik 2009). Three things must be said together:
   - **`vacant_network/checkpoint.py:144-155` has the same hole one level up.**
     `verify_checkpoint_chain` only walks `prev_checkpoint_sig` backwards and requires the
     first to be null; **drop the last few checkpoints and the rest still passes**
     (measured: 4 of 4 pass, dropping the last 2 still passes, removing an interior one
     fails, removing the first fails).
   - **Signing the count into every entry does not help.** `seq` already *is* the count, and
     every entry of a truncated prefix remains self-consistent. **A length commitment only
     works if it is exogenous** — held by someone else, or timestamped before the truncation.
   - To detect it, publish `Logbook.head()` externally or have it countersigned. Vacant does
     not do this for you.
6. **A signature identifies a key — not a person, and not the truth.** A receipt proves
   "this key said this and it has not been altered since"; it does **not** prove the
   statement is true (`vacant_network/peerexec.py:117-120`). On the product path the receipt is
   signed by the **delivering party itself** (`vacant_network/ecosystem.py:641-642`), and the
   private key is a plaintext PEM readable by the same OS user (`vacant_network/body.py:160` calls
   `identity.save` with no passphrase). Key custody is a deployment assumption; software
   cannot *prevent* forgery by root.
7. **Not a security boundary.** `run_python` runs in a separate process, a scratch cwd,
   under CPU limit and timeout; it blocks the common early `exit(0)`, same-file hidden-test
   reads and process/file APIs, but it is **not** a complete malicious-code boundary.
   Untrusted code belongs in a container, gVisor, or a separate VM. There is no working
   Windows sandbox branch in `vacant_network/checks.py`.
8. **Majority vote has a mathematical ceiling**: at most ⌊(k−1)/2⌋ corrupted executors.
   Past that the mechanism inverts, and **it cannot know which side of the threshold it is
   on**.
9. **No defence against corruption of the acceptance suite itself**: replace the suite with
   "it loads, therefore it passes" and every vote is honest, every chain verifies, every
   metric is full — while the system ships garbage. The residual is always reported as
   **two numbers**: +2.72 pp achievable, +4.35 pp hindsight ceiling.
10. **The renderer and the sandbox remain trusted inputs.** Trust is relocated, not
   abolished: a renderer bug makes k machines wrong **consistently**, and the dispute rate
   stays 0.
11. **Sybil resistance raises cost; it does not prevent.** Minting a new identity currently
    costs nothing.
12. **n is small.** LCB v2 at n=120 resolves roughly 12 pp differences; ±5 pp needs 278 tasks.
13. **Bank characteristics.** "Visible filtering is lossless" is partly a property of these
    banks. Where the acceptance suite is not a subset of the real requirement, refusal will
    kill good answers.
14. **The five replications share the same 120 tasks.** Seeds change ordering, persona and
    sampling — not the tasks. Bank-specific effects do not replicate away.
15. **Two backends are two inference conditions** (thinking / non-thinking), not just two
    version numbers. Per-set absolute values and token counts are a mixture of the two.
16. **Contamination cannot be ruled out.** HumanEval+ / MBPP+ (2021) are almost certainly in
    every modern model's training set; a higher delivery rate **cannot be distinguished**
    from "these tasks entered the training set".
17. **An evidence pack is self-consistent, not true.** `SHA256SUMS` **detects** tampering
    after the fact; it does not **prevent** it.
18. **The reconciliation is same-origin.** The three reconciliation rules in
    `ops/gain/replay/verify_run_receipts.py` (verdict count == row count, task_id sets equal,
    attempt count >= verdict count) compare **two records written by the same process**. They
    catch asymmetric omissions (bugs); they **cannot** catch both sides failing to write
    together (malice). Real reconciliation requires at least one end held by a party with
    different interests — that is not in place.
19. **Not a proof.** A demo may say "you can see an improvement"; "proves an improvement" is
    reserved for a pre-registered batch run.
20. **The `vacant run` proxy cannot stop a deliberate bypass.**
    `vacant_network/vrun/wireproxy.py:45-47` says so verbatim: "**records, does not verify**: the
    proxy only proves 'these bytes went through me'; it does not prove the upstream
    actually did as asked, and it **does not stop the agent from taking another route
    around it**." In the formal vocabulary of boundary 2: **Saltzer & Schroeder 1975's
    complete mediation is a condition this system does not satisfy.** Making "once wired
    up, it cannot escape" true requires egress blocking on top
    (`ops/vacantrun/block_egress.sh`, root once, **repo checkout only**).
21. **Chain integrity ≠ completeness — and a run with zero requests still gets
    `chain_ok=true`.** Measured in the 2026-09-19 clean room: a fake agent
    (`sh -c printf`, not a single model call) produced a receipt chain of
    `entries 2 / verified 2 / failed 0 / chain_ok=true`, while the same
    `run_RUN-ON.json` reports `requests_seen` = **0**. ⇒ **The chain guarantees "what I
    wrote down was not altered", not "everything that should have happened did"** — the
    same thing as boundary 5's truncation / omission attack
    (Ma & Tsudik 2009, DOI [10.1145/1502777.1502779](https://doi.org/10.1145/1502777.1502779))
    seen from the other side. So **`requests_seen > 0` is the only field on the receipt
    that proves mediation actually happened**; "I set the environment variable" is not.
    Verbatim in
    [`docs/INSTALL_LOG_20260919.md`](https://github.com/cosmopig/Vacant/blob/main/docs/INSTALL_LOG_20260919.md) §12.
22. **The `model` field is not evidence, and an unnamed wire falls through to a public
    API default.**
    - **LM Studio does not check the model id**: ask it as `gpt-4o-mini` and the response
      body comes back with `"model": "gemma-4-12b-it-qat"` — **nothing anywhere errors**
      (measured,
      [`docs/AGENT_COMPAT.md`](https://github.com/cosmopig/Vacant/blob/main/docs/AGENT_COMPAT.md) §2.3).
      `model` on a receipt records *who claimed what*, not *who answered*. Which is also
      why **misreporting a model name in order to get wired up is forbidden**: it
      falsifies the receipt and runs straight into the accountability framing.
    - ~~**A wire with no upstream named is forwarded to the public API default.**~~
      **Closed on 2026-09-19** (`DECISION_20260919_V1_GATES.md`): an unnamed wire now
      resolves to a **refusing local sink** (`envmap.SINK_UPSTREAM`, an `.invalid`
      hostname) and `wireproxy` returns 502 **before opening any connection** — no DNS
      lookup, no bytes, works offline. Going to the public API must be **stated**:
      `vacant run --allow-public-upstream` or `VACANT_RUN_ALLOW_PUBLIC_UPSTREAM=1`.
      ⚠ **Runs that pin both upstreams are entirely unaffected** (the 20-cell five-agent
      matrix), and so are runs where no traffic ever takes that route (pi's 40 cells).
      ⚠ **This blocks "the route nobody named", not "egress"**: pointing an upstream at a
      public API yourself is still allowed (you stated it), and an agent bypassing the
      proxy is still not blocked — the structural fix for *that* is still
      `block_egress.sh` (V3).
      At repo HEAD, `vacant_network/vrun/launcher.py` writes this down per run as
      `upstreams` / `upstreams_defaulted` / `upstreams_sinked` / `wire_blocked`. ⚠ **Read `upstreams_defaulted` precisely** (`AGENT_COMPAT.md` §10.6): it says
      "nobody named an upstream for this route, so traffic *would* go to the public API",
      **not** "traffic already left the machine". To decide whether anything actually
      went out, look at `wire_by_protocol` and the `upstream` field in
      `wire_*/index.jsonl` — in the Codex run `upstreams_defaulted` listed `anthropic`
      while **not one call used that route**; in the Claude Code run both were true
      (listed, *and* one `HEAD /api/hello` really went out).
      ⚠ And **`vacant-network` 0.7.0 on PyPI does not have those two fields yet**
      (the version was not bumped), so you will not find them in a pip-installed
      `run_RUN-ON.json`.
23. **Miss one environment variable and you get a run where every field looks like a
    legitimate refusal — while traffic really did leave for a third party.** This is not
    an abstract risk; it is a live specimen caught on 2026-09-19 (`AGENT_COMPAT.md` §12.2,
    control C): with `CUSTOM_BASE_URL` absent, Hermes **does not error**. It walks quietly
    to the end of its resolution chain, hits the hard-coded
    `https://openrouter.ai/api/v1`, and comes back with
    `HTTP 401: Missing Authentication header`. That run's receipt reads:

    ```
    requests_seen = 0      wire_by_protocol = {}      agent_rc = 0
    stop_reason   = visible_fail                      exit code = 20
    ```

    **Every field except `requests_seen` is identical to a legitimate refuse cell** —
    `agent_rc` is `0`, exactly as in the three real refuse cells of §8–§10 — and by
    boundary 21 (a zero-request run still gets `chain_ok=true`, which we measured
    ourselves) **the chain verifies too**.
    ⇒ This is the live specimen for `envmap` honest boundary 1 ("a variable missing from
    the list means that path was not mediated, and there is no error message"), and it is
    why boundary 21 matters: **`requests_seen` is the only field here that separates "the
    gate stopped a real delivery" from "nothing happened and the traffic went to somebody
    else's server."** The structural fix is still egress blocking
    (`ops/vacantrun/block_egress.sh`, V3), **which has not been measured**.

Full list in [`docs/VACANT_COMPLETE_2026-09-12.md`](https://github.com/cosmopig/Vacant/blob/main/docs/VACANT_COMPLETE_2026-09-12.md) §四.

### Where it is fair to be strong

These are true and have code behind them:

- **The intake check re-verifies everything; getting past it takes the signing key** (by
  default a plaintext file in the same OS account). `vacant_network/receipt.py` plus
  `controller.verify_delivery` **recompute five sha256 digests** (request, task, tests,
  answer, trust card), verify the Ed25519 signature, compare `chain_head` / `stream_id` /
  `branch_id` against the **chain as it stands right now**, confirm every review is bound to
  this exact delivery, and only then `policy.admit`. The launch right is claimed with
  `os.O_EXCL` (`vacant_network/controller.py:372`), so **a receipt can be consumed exactly once**.
  Enforcement happens at **acceptance time**, not execution time — and that part really works.

- **A self-report is never taken on faith.** The ecosystem runs the verifier itself
  (`vacant_network/ecosystem.py:531`), and the controller runs it **again, independently**, before
  launching anything downstream (`vacant_network/controller.py:299-300`).
- **The acceptance sandbox is two processes.** Test code in the runner, candidate code in a
  separate worker, talking over stdin/stdout with a nonce (`vacant_network/checks.py:577-600`,
  `444-457`). Verbatim comment at `ops/gain/gain_run.py:957`: *"the candidate worker cannot
  see this test code"*. The candidate **structurally cannot read the tests** — it is not a
  blocklist.
- **"Not measured is not passed" is written as code**:
  `"all_pass": bool(total > 0 and passed == total and complete)` (`vacant_network/vrun/acceptance.py:1110`);
  likewise the gauge requires `n_broken >= 1`, so an empty stub set cannot succeed vacuously.
- **Refusal really happens**: in R532's 836 tasks the gated arm refused 25 deliveries and
  the loop arm 68 — and refusals are in the denominator of every rate.

---

## What it is not

- **Not an agent.** It stands at the delivery exit of *any* agent: gate, receipts, multi-party attestation.
  Who writes the code is not its business.
- **Not a prompting trick.** The three loop arms share verbatim identical feedback
  templates, truncation rules, sandbox and timeouts (red line KS-1 has an executable
  guard); the only difference is the mechanism.
- **Not "trust".** The terminology is **accountability**. The classical definitions
  (Gambetta 1988, Mayer 1995) put "acting without monitoring" into the necessary conditions
  for trust, and monitoring is the entire content of this system.

---

## Architecture

| Layer | Modules | What it carries |
|---|---|---|
| L0 crypto | `vacant_network/canonical.py`, `identity.py`, `crypto.py` | the one serialization every signature uses; Ed25519 keypair + `vacant_id` |
| L1 ledger | `vacant_network/logbook.py`, `envelope.py`, `checkpoint.py`, `attest.py`, `receipt.py` | append-only hash chain (`stream_id` = genesis hash); signed envelopes; checkpoints that chain to each other |
| L2 accountability | `vacant_network/registry.py`, `reputation.py`, `router.py`, `auditor.py`, `memory.py`, `dashboard.py` | discovery + reputation index, 5-dimensional Beta, on/off switch, deterministic re-audit (**the dashboard is not a source of accountability**) |
| L3 banks and gauge | `vacant_network/codebench.py`, `suitespec.py`, `suitegauge.py` | MBPP+, LiveCodeBench v1–v3, HumanEval+; **acceptance suites are data, not code**; the gauge is two-sided (**one-sided guarantee**) |
| L4 experiment | `ops/gain/*`, `vacant_network/peerexec.py`, `record.py`, `research.py` | nine-arm runner, arbiter (four states, Holm, intervals, `--selftest` / `--mutation-check`), attestation layer, RECORD_SPEC packs |
| L5 exhibit | `vacant_network/entrycost.py`, `examples/receipt_viewer_multiparty.html` | mechanism simulation (sub-second on site), single-file offline receipt viewer |

**Nine arms**: `OFF` (one-shot, 1.00 calls), `ON` (reputation routing + K=3 review + one
revision, ≈5), `OFF5` (five-way vote, 5.00), `CONFORM` (acceptance gate with early stop,
1.3–1.7), `EQ5` (equal budget, exactly 5.00), `ONR` (routing isolated), `H-PI` / `H-OC` /
`H-MIX` (three revision loops).
**Why `OFF5` and `EQ5` must exist**: `ON` beating `OFF` is nearly guaranteed because it
spends five times the calls. Claiming "the mechanism works" from 1 call versus 5 is passing
off cost as mechanism.

---

## Running from source

The PyPI wheel **does not include `ops/`** (the experiment runner). Recomputing experiment
numbers requires a clone.

```bash
git clone https://github.com/cosmopig/Vacant.git && cd Vacant
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest tests/ -q

# things you can see with zero model calls
open examples/receipt_viewer_multiparty.html                       # Linux: xdg-open
.venv/bin/python ops/gain/replay/verify_run_receipts.py --glob 'runs/g_r532_*'
.venv/bin/python ops/gain/analyze_r529.py --selftest
.venv/bin/python ops/gain/analyze_r529.py --mutation-check
.venv/bin/python ops/gain/r532/analyze_r532.py --selftest
```

⚠ The **136 `_analysis_*` directories under `runs/` are derived artefacts, not evidence** —
their input is `runs/g_*/rows.jsonl`. Read [`runs/INDEX.md`](https://github.com/cosmopig/Vacant/blob/main/runs/INDEX.md) before citing
any run.

---

# For AI

The integration contract for coding agents. The **full version, with every signature and a
machine-readable facts block, is [`AGENTS.md`](https://github.com/cosmopig/Vacant/blob/main/AGENTS.md)**; the index is
[`llms.txt`](https://github.com/cosmopig/Vacant/blob/main/llms.txt). What follows is the part you should not miss.

## A. Which shape is actually binding

| Shape | Entry point | Binding on the agent? |
|---|---|---|
| **Library** | `vacant_network.agent.Vacant` (`vacant_network/agent.py:51-103`) | **No — voluntary.** `self.brain` is a public attribute; code that does not call Vacant does not involve Vacant. |
| **MCP tool** | `vacant_network.mcp_server` (`vacant_network/mcp_server.py:184-210`) | **No — persuasion only.** The `delegate` docstring says "THE PREFERRED PATH". A model that ignores it is not intercepted and nothing detects that. |
| **Controller** | `VacantFirstController.delegate_then_run` (`vacant_network/controller.py:304-530`) | **Yes — for the subprocess it spawns itself.** Verified delivery first, then `shell=False` exec. |
| **Harness owns the loop** | e.g. `ops/gain/r530/openwork_arms.py:642-696` | **Yes — the harness is the loop.** |

**The right framing is "receiving desk", not "mandatory layer".** Enforcement happens at
**acceptance time** — a delivery without a verifiable receipt is not accepted, and **getting
past that check takes the signing key** (assuming key custody: the honest boundary in
`vacant_network/receipt.py` explicitly states "under key custody"; when the same OS user
can read the key, this check does not stop programs on the same machine, and the deployment
layer must separate the key from the agent with a sandbox or ACLs).
`vacant_network/receipt.py` + `controller.verify_delivery` recompute five sha256 digests,
verify Ed25519, compare `chain_head`, and `os.O_EXCL` makes a receipt consumable exactly
once. Enforcement does **not** happen at execution time: making Vacant the single exit on a
machine takes containers, ACLs or egress policy, which is the deployment layer's job. Same
pattern as in-toto / SLSA / Sigstore in supply-chain security.

Precisely: of Saltzer & Schroeder's (1975) three reference-monitor conditions, Vacant
satisfies only **small enough to be verified**. It is **not tamper-proof**: the record is
**tamper-evident**, but the signing key is a file readable by the same OS user (see the ⚠
at the top), so a program holding it, including the agent, can rewrite the whole chain. It
does **not** satisfy complete mediation either — the unavoidable consequence of being
optional, not a defect. With the library or MCP shapes the honest description is "the
agent's verified work is accountable", not "the agent is constrained".

## B. Where to intercept

1. **Just a pass/fail bar** → call `vacant_network.checks.run_python_check`. No identities, no
   chain, no configuration.
2. **An audit trail of attempts** → add a `Logbook` and append every attempt.
3. **A tamper-evident suite** → express it as a `SuiteSpec` and commit it with
   `commit_suite_with_gauge` *before* any candidate exists. The executor then runs only the
   code it rendered from the spec, so a supplier cannot disguise a program as a test.
4. **k independent parties** → `peerexec.select_by_quorum`; disagreement names the key.

   Three things the signatures do not tell you, and one of them costs you an afternoon:

   - `drafts` elements are **`(code, worker_id)`** — source first, name second. Both are
     `str`, so **swapping them is not a type error**: every "draft" fails the suite, the
     panel agrees unanimously, and you get `refused=True` / `shipped_index=None` with
     three chains that all verify. That is indistinguishable from the mechanism correctly
     rejecting bad work — and refusal is a legitimate output of this system.
     `select_by_quorum` applies a cheap **heuristic** shape check and raises
     `peerexec.DraftOrderError` when the order looks reversed. It **has false negatives**
     (both slots looking like code, or a draft with no newline and no `def `), so do not
     read it as "the wrong order is always caught".
   - `task` must carry **`entry_point`** (the function the suite exercises). The entry
     point belongs to the *task*; the suite's copy is only checked against it. Without it
     you get `SuiteSpecError(code="entry_point_unbound")` — **even when the `SuiteSpec`
     you passed in declares `entry_point='solve'`**.
   - A suite written as a mapping **requires `"v": 1`** (the spec version; 1 is its only
     legal value):

     ```python
     suite = {"v": 1, "dialect": "mbpp", "entry_point": "solve",
              "tests": [{"args": "[1, 2]", "expected": "3"}], "cmp": {}}
     ```

     Omitting it gives `bad_version:None`. `SuiteSpecError` carries `.code`
     (machine-readable; this is what lands on the chain and in `refusal_reason`) and
     `.hint` (human-readable). **Branch on `.code`, never on `str(exc)`.**
5. **The agent must not be able to ship unverified work** → `VacantFirstController` plus an
   OS boundary (§A).

**What the agent has to cooperate with**: return code that **defines the declared entry
point** (the gate calls `entry_point(*args)`; it does not read prose); **tolerate refusal**
(an exhausted budget is a refusal, and shipping the last candidate anyway deletes the only
thing the gate does); **never receive the hidden tests** (held-out data must not enter a
prompt, a retry message or a lesson — feedback abstracts to the *shape* of the failure,
red line A4).

## C. Verifiable invariants

- **I-1** Edits and interior deletions are caught; so is removing genesis.
- **I-2** The candidate **structurally cannot read the test code** — separate processes, a
  nonce-tagged literal-only RPC (`vacant_network/checks.py:577-600`, `444-457`).
- **I-3** Self-reported success is never taken on faith (`ecosystem.py:531`, then
  `controller.py:299-300` independently).
- **I-4** "Not measured" is failure, in code:
  `bool(total > 0 and passed == total and complete)` (`vacant_network/vrun/acceptance.py:1110`); the gauge
  requires `n_broken >= 1`.
- **I-5** The gauge is two-sided: the reference must pass **and** every known-bad stub must
  be rejected.
- **I-6** `suitespec.render(spec)` is deterministic, so `render_sha256` is comparable across
  machines.
- **I-7** Refusal really happens and is counted: R532, 836 tasks — 25 gated refusals, 68
  loop refusals.

## D. Boundaries that bite integrations

All 19 above apply. The four that will bite you:

- **H-1** The premise: no executable acceptance suite, no free referee.
- **H-2** Passing the suite is not meeting the requirement
  (`suitegauge.py:30-33`, one-sided guarantee). Measured: 14.8% false delivery even gated.
- **H-3** The chain gives **integrity, not completeness**: it **does not detect truncation**
  (a truncation / omission attack, Ma & Tsudik 2009). `checkpoint.py:144-155` has the same
  hole. Signing the count into each entry **does not help** (`seq` already is the count; a
  truncated prefix stays self-consistent) — a length commitment must be **exogenous**.
  Publish `Logbook.head()` externally or countersign.
- **H-5** **The published wheel has no default acceptance criterion.**
  `suitegauge.default_runner` and `peerexec.sandbox_probe` delegate to
  `ops.gain.gain_run.meets_demand`, which ships only in the git repository — it carries the
  experiment's own sandbox import allow-list and `infra_void` semantics, and a second copy
  of the acceptance criterion is exactly the drift both docstrings forbid. Without `ops/`
  they raise `vacant_network.suitegauge.OpsRunnerUnavailable`, whose message contains the fix.
  **Inject instead**: `gauge_suite(..., runner=my_runner)`,
  `Executor.new(..., probe=my_probe)`, where
  `runner(code, check_code, entry_point, timeout_s) -> (ok, message)`;
  `vacant_network.checks.run_python_check` is a ready foundation.

## E. Common mistakes

| Wrong | Right | Why |
|---|---|---|
| `VACANT_ENDPOINT=http://host:8765` for the experiment runner | `VACANT_GAIN_API=http://host:8765/v1/chat/completions` | Three variables, three shapes. `VACANT_GAIN_API` (`ops/gain/brain_cline.py:134`) is the **full path**; `VACANT_ENDPOINT` (`vacant_network/substrate.py:171`) is a base URL; the CLI uses `VACANT_MCP_BASE` + `VACANT_MCP_MODEL` + `VACANT_MCP_API`, and the last must be exactly `responses` or `openai`. |
| Gating on `contains` / `regex` | `equals` / `json_schema` / `run_python` | The first two are exploration checks; they cannot carry a delivery or authorize a launch. |
| Recording only successes | Append every attempt | A success-only chain answers no interesting question. |
| Reading a valid chain as "the work is correct" | Read it as "the record is unaltered" | Boundary 6: a signature identifies a key, not the truth. |
| Reading a valid chain as "nothing is missing" | Publish heads or countersign | H-3: integrity != completeness. |
| Using `seq` / an entry count as truncation protection | An exogenous length commitment (held elsewhere, or timestamped earlier) | `seq` is the count; a truncated prefix stays self-consistent. |
| Treating `verify_run_receipts.py` reconciliation as an independent audit | Treat it as a same-origin self-check | Both sides are written by the same process: catches bugs, not malice. |
| Calling Vacant a "mandatory layer" | "receiving desk": a delivery without a verifiable receipt is not accepted (a receipt only proves the signer held that key and the record was unaltered afterward) | It does not satisfy complete mediation; a machine-wide single exit is the deployment layer's job. |
| `pip install vacant` | `pip install vacant-network` | `vacant` on PyPI is an unrelated DNS tool. The **import** name is still `vacant`. |
| Catching `ImportError` around `Executor.new(id).attest(...)` | Inject: `Executor.new(id, probe=...)` | H-5; the exception is `OpsRunnerUnavailable`. |
| Shipping the last candidate on exhaustion | Refuse, and count it as a failure | It deletes the only thing the gate does. |
| Pasting hidden-test text into a retry prompt | Feed the *shape* of the failure | Red line A4; quoting held-out data invalidates the measurement. |
| Calling it a "trust layer" | "accountability layer" | See above. |
| Citing `runs/_analysis_*` as source data | Cite `runs/g_*/rows.jsonl` | Those 136 directories are **derived**; citing them feeds a conclusion back to itself. |

## F. Machine-readable facts

The full block is [`AGENTS.md` §9](https://github.com/cosmopig/Vacant/blob/main/AGENTS.md#9-machine-readable-facts). Summary:

```json
{
  "schema": "vacant.facts/1",
  "package": {"pypi_name": "vacant-network", "import_name": "vacant_network", "version": "0.8.0",
              "requires_python": ">=3.11",
              "runtime_dependencies": ["cryptography>=42", "mcp>=1.26,<2", "jsonschema>=4.21"],
              "license": "MIT", "console_script": "vacant", "module_count": 50, "test_files": 78},
  "terminology": {"use": "accountability", "never_use": ["trust layer"]},
  "enforcement": {"model": "receiving desk, not a mandatory wrapper and not an agent framework",
                  "framework_agnostic": "operates on the deliverable, not on how the agent ran",
                  "recommended_shapes": ["library", "mcp_tool", "controller"],
                  "not_recommended_for_integrators": "harness_owns_loop",
                  "enforced_at": "acceptance time", "not_enforced_at": "execution time",
                  "prior_art": ["in-toto", "SLSA", "Sigstore"],
                  "reference_monitor_properties_Anderson_1972": {
                    "tamper_proof": false, "tamper_evident": true, "small_enough_to_verify": true,
                    "complete_mediation": false},
                  "library": "voluntary", "mcp_tool": "advisory",
                  "controller": "binding on its own spawned subprocess only",
                  "harness_owns_loop": "binding",
                  "machine_wide": "requires container / ACL / egress policy"},
  "chain_guarantees": {"integrity": true, "completeness": false,
                       "truncation_attack": "not detected (Ma & Tsudik 2009)",
                       "also_affects": "vacant_network/checkpoint.py:144-155",
                       "seq_does_not_help": true,
                       "fix": "an exogenous length commitment"},
  "reconciliation": {"tool": "ops/gain/replay/verify_run_receipts.py", "same_origin": true,
                     "catches": "asymmetric omissions (bugs)",
                     "does_not_catch": "both sides omitting together (malice)"},
  "headline": {
    "gate_plus_resample_vs_one_shot_pp": {"12b_five_reps": [14.17, 18.33, 17.50, 19.17, 18.97],
                                          "27b_pooled": 7.89},
    "loop_vs_one_shot": {"12b": "15/15 Holm, +17.5..+29.2 pp", "27b_pooled_pp": 4.67},
    "loop_vs_resample": {"status": "not established",
                         "12b_reps_pp": [5.83, 4.17, 0.83, 2.50, 4.31], "12b_holm": "0/5",
                         "27b_pooled_pp": -3.23, "27b_quotable_state": "RULED_OUT"},
    "false_delivery_pp": {"ungated": 25.24, "gated": 14.80, "n": 836}
  },
  "retracted_claim": {
    "was": "R532 V/GT 43/43 CLEAN (read as: across the run)",
    "is": "the HMIX arm is 43/43 CLEAN; the classical seven arms, OFF and CONFORM included, were never scanned",
    "cause": "ops/gain/harness_vgt_audit.py:746 skips any arm not in VARIANTS = (HPI, HOC, HMIX) at ops/gain/harness_arms.py:65",
    "fix": "default changed to full audit: a green light obtained by forgetting a flag is the condition that let the hole exist",
    "status": "retroactive sweep complete 2026-09-18T11:58:32+0800",
    "evidence": "ops/gain/vgt_retro_audit_20260918.json",
    "sweep": {
      "scope": "v3 (ten arms, per-arm fail-closed)",
      "runs": 179, "CLEAN": 165, "UNVERIFIABLE": 10, "VIOLATION": 4,
      "needles_checked": 3486403,
      "cited_batches_clean_per_arm": {
        "R460": {"blocks": "6/6", "per_arm": {"OFF": 120, "CONFORM": 196, "OFF5": 602, "HPI": 187, "HOC": 283, "HMIX": 163}},
        "R460R": {"blocks": "30/30", "per_arm": {"OFF": 608, "CONFORM": 1029, "OFF5": 3032, "HPI": 958, "HOC": 1488, "HMIX": 890}},
        "R529": {"blocks": "37/37", "per_arm": {"OFF": 717, "CONFORM": 936, "HMIX": 844}},
        "R532": {"blocks": "43/43", "per_arm": {"OFF": 836, "CONFORM": 1122, "HMIX": 1144}}
      },
      "newly_closed": "R532 CONFORM, 1122 records, first ever dynamic audit, zero violations; CONFORM is the subtrahend of delta_C, so the rival reading 'a CONFORM leak would push delta_C more negative, same direction as observed' is now ruled out",
      "UNVERIFIABLE_detail": "all 10 are aborted runs with preflight only and zero arm records, so there is nothing to audit; UNVERIFIABLE is an honest verdict, neither clean nor dirty",
      "VIOLATION_detail": {
        "where": ["runs/g_r530_s1_1004_1", "runs/g_r530_s2_1003_1", "runs/g_r530_s2_1004_2", "runs/g_r530_s3_1003_1"],
        "rule": "hidden_file_in_workspace",
        "on_inspection": "the model's own same-named test files: sha256 differs from the pinned hidden tests, non-trivial-line overlap is zero or 2-3 lines of the form `got = solution.redact(line)`, and the same task yields entirely different content in s1 vs s2 (real GT would be identical across runs)",
        "rule_assumption": "only the harness can place such a file; it did not anticipate a model naming its own test file test_hidden.py",
        "tighten_the_rule": "UNRESOLVED"
      }
    },
    "bounds": [
      "CLEAN only guarantees that the literal repr of `hidden \\ visible` does not appear in harness-authored system/user text; semantic paraphrase, and whatever the excuse rules cover, are not detected",
      "bank is inferred (bank_inference field), not recorded by the run; runs before R529 had no --record-bank-field",
      "the closing analyzers still read the old evidence: analyze_r529.py vgt_gate() and analyze_r532.py gates_post() read vgt_v2_<block>.json whose per_arm is HMIX only; the standing substitute evidence is ops/gain/vgt_retro_audit_20260918.json and those two analyzers have not been updated",
      "the 179 are not all clean: 4 VIOLATION and 10 UNVERIFIABLE remain"
    ],
    "do_not_claim": "V/GT clean across all 179 archived runs; per-arm CLEAN is established only for R460, R460R, R529 and R532, and only with the scope and bounds above stated alongside"
  },
  "denominators": {"HumanEval+": "156, not 164", "MBPP+": "371 of 378",
                   "LCB v2": 120, "LCB v3 medium": 135, "LCB v3 hard": 54}
}
```

---

## Research discipline

- **Pre-registration.** Thresholds, families, denominators, interval methods, the state
  table and the **falsification conditions** are frozen before the data exists.
- **Holm.** The family is the tests *within one replication*. Throwing five replications'
  tests into one Holm would quietly turn "replication" into "one experiment with n=600".
- **Complete-case.** `infra_void` rows are never back-filled; worst-case bounds are reported
  alongside.
- **Replication.** The claim rule is fixed in advance; when it is not met, the results are
  listed one by one. **"Run it three times first" and "conclude from three runs" are
  different things.**
- **Adversarial re-checking.** Every outward claim is handed to an independent agent whose
  job is to refute it. In the first round, 3 of 12 were refuted and 3 judged overstated; all
  of them stay in [`examples/verdicts.py`](https://github.com/cosmopig/Vacant/blob/main/examples/verdicts.py).
- **After-the-fact corrections are recorded too.** R532's state table had no direction guard
  and its own "stronger model" premise did not hold — both were found after seeing the data,
  and both are written verbatim into the DECISION file (AMEND1 / AMEND2). The frozen
  criteria were not changed to suit the result.
- **Refuted claims are kept.** A system that claims accountability and cannot be held
  accountable for its own claims has no content.

---

## Documents

| File | Contents |
|---|---|
| [`AGENTS.md`](https://github.com/cosmopig/Vacant/blob/main/AGENTS.md) / [`llms.txt`](https://github.com/cosmopig/Vacant/blob/main/llms.txt) | **the integration contract for AI** and its index |
| [`CHANGELOG.md`](https://github.com/cosmopig/Vacant/blob/main/CHANGELOG.md) | 0.6.0 → 0.7.0 is a different codebase |
| [`docs/VACANT_COMPLETE_2026-09-12.md`](https://github.com/cosmopig/Vacant/blob/main/docs/VACANT_COMPLETE_2026-09-12.md) | the single entry point for numbers |
| [`docs/BANKS_HOWTO.md`](https://github.com/cosmopig/Vacant/blob/main/docs/BANKS_HOWTO.md) | how to re-run the task banks |
| [`docs/INSTALL_LOG_20260919.md`](https://github.com/cosmopig/Vacant/blob/main/docs/INSTALL_LOG_20260919.md) | **verbatim from-scratch install transcript**: stock Ubuntu 24.04, 27 s end to end, three stuck points |
| [`docs/VACANT_RUN.md`](https://github.com/cosmopig/Vacant/blob/main/docs/VACANT_RUN.md) | full `vacant run` usage, on-disk shapes, §4 honest boundaries (none omitted) |
| [`docs/AGENT_COMPAT.md`](https://github.com/cosmopig/Vacant/blob/main/docs/AGENT_COMPAT.md) | per-cell measurements and wiring for five agents (§8–§12; all five have real-model evidence); **single source of truth for the L-real / L-fake / L-none grades** |
| [`docs/HMIX_ARCHITECTURE_2026-09-11.md`](https://github.com/cosmopig/Vacant/blob/main/docs/HMIX_ARCHITECTURE_2026-09-11.md) | the loop: six parts, verbatim prompts, what it cannot do |
| [`DECISION_20260912_R460R_FABLE_AUDIT_REPLICATIONS.md`](https://github.com/cosmopig/Vacant/blob/main/decisions/DECISION_20260912_R460R_FABLE_AUDIT_REPLICATIONS.md) | five-replication closing audit |
| [`DECISION_20260912_R529_FABLE_AUDIT_CROSS_BANK.md`](https://github.com/cosmopig/Vacant/blob/main/decisions/DECISION_20260912_R529_FABLE_AUDIT_CROSS_BANK.md) | cross-bank closing audit |
| [`DECISION_20260917_R532_STRONGER_MODEL_PREREG.md`](https://github.com/cosmopig/Vacant/blob/main/decisions/DECISION_20260917_R532_STRONGER_MODEL_PREREG.md) | the 27B round + AMEND1 / AMEND2 |
| [`ops/gain/r532/results_r532.json`](https://github.com/cosmopig/Vacant/blob/main/ops/gain/r532/results_r532.json) | citable source for every R532 figure |
| [`runs/INDEX.md`](https://github.com/cosmopig/Vacant/blob/main/runs/INDEX.md) | which runs are evidence and which are derived |
| [`examples/verdicts.py`](https://github.com/cosmopig/Vacant/blob/main/examples/verdicts.py) | **single source of truth for verdicts** |

---

## Citation

See [`CITATION.cff`](https://github.com/cosmopig/Vacant/blob/main/CITATION.cff).

```bibtex
@software{vacant_2026,
  author  = {cosmopig},
  title   = {Vacant: an accountability layer for AI agents},
  year    = {2026},
  url     = {https://github.com/cosmopig/Vacant}
}
```

## License

[MIT](https://github.com/cosmopig/Vacant/blob/main/LICENSE).
