<p align="center"><img src="https://raw.githubusercontent.com/cosmopig/Vacant/main/docs/assets/vacant-8bit.svg" width="560" alt="VACANT"></p>

<p align="center"><b>English</b> · <a href="https://github.com/cosmopig/Vacant/blob/main/README.zh-TW.md">繁體中文</a> · <a href="https://github.com/cosmopig/Vacant/blob/main/README.ja.md">日本語</a></p>

# Vacant

**Your coding agent says "done". Vacant checks the record before you believe it.**

Vacant hooks into your coding agent and records every step it takes (tool calls, files read, what
changed) into a signed log. When the agent says it is done, Vacant checks that log for near-certain
problems and sends the agent back in the same session, up to two rounds, with no extra prompt from
you. It never judges whether an answer is *right*. **Measured end to end with a real model on pi
only** (`pi --print`); the Claude Code, OpenCode and Codex hooks work the same way but have been
verified with scripted models only.

## 1. See it work (10 seconds, no agent or model needed)

```bash
pipx install vacant-network   # not "vacant": that is another PyPI package. Python 3.11+, macOS/Linux
vacant demo                   # a scripted agent says "done" without the file; Vacant sends it back
```

## 2. Hook it into your agent

```bash
vacant install                # one hook per agent found: pi, Claude Code, OpenCode, Codex
vacant adapters               # hook in place? agent version compatible?
```

pi must be the current package. If you have the old one (0.73.1, which never runs the check):
`npm uninstall -g @mariozechner/pi-coding-agent && npm install -g @earendil-works/pi-coding-agent`.

## 3. Use your agent as usual, in a project folder

```bash
cd your-project && pi         # or claude / opencode / codex. Vacant ignores ~ and /
```

No contract, config file, key or environment variable. A turn with nothing wrong is untouched.
**Sent back** (only when the record makes it near-certain): a file the request asked for does not
exist (the message says so if it was written outside the project folder, or is there but empty); "tests pass" with no passing test run in the record; a failed step skipped over; a file you
named never opened; a concrete value with no source in anything the task read or ran.
**Everything else** goes only into a delivery note for you, never to the model. The note also lists
files written outside the project folder (path only).

`pi -p` sends back too. `opencode run` cannot (it ends at the first idle), so the check runs once
afterwards, for you. In both, if something is still open, one line goes to stderr; `VACANT_QUIET=1` silences it.

## 4. See the result

```bash
vacant dashboard --open       # http://127.0.0.1:7790, read-only; runs until Ctrl-C
vacant adapters               # "last delivery check" should now show a time, not "never"
```

The dashboard shows every recorded step, send-back and delivery note per project (notes are also in
`~/.vacant/trace/projects/<hash>/delivery.md`). Undo: `vacant uninstall` removes the hooks,
`pipx uninstall vacant-network` the package; your records stay in `~/.vacant` until you delete them.

## Honest limits

- It catches "said done, but the record says otherwise". It does not catch a wrong answer that every
  step supports. What was measured, with conditions: [full README](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.en.md).
- The interactive pi and OpenCode TUIs were also run once each with a small real local model
  (Qwen2.5-3B, 2026-11-29): the send-back showed up in the session and the note was written (pi also
  printed the note line in the session). Claude Code and Codex TUIs: scripted models only. Small
  models often do not fix what they are sent back for. The record is tamper-evident, not
  tamper-proof; an agent can remove its own hook. Making Vacant the only way out of a machine is a
  deployment job (accounts, ACLs, branch protection).

## More

- Your own executable acceptance checks before delivery: `vacant contract quick --help`, then
  `vacant check` / `submit` / `release` ([docs](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.en.md)).
- Full README (architecture, measurements, research history): [English](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.en.md) ·
  [繁體中文](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.zh-TW.md) · [日本語](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.ja.md)
- `vacant --help` · [CHANGELOG](https://github.com/cosmopig/Vacant/blob/main/CHANGELOG.md) · [For AI agents](https://github.com/cosmopig/Vacant/blob/main/AGENTS.md) · MIT license
