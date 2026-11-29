"""tools — **這個工具是哪一類**：讀、寫、殼層、搜尋、抓網頁、子 agent。

這支在架構裡承重什麼：`recorder.py`（子 agent 的父呼叫不算「同時進行」、唯讀工具不會寫檔）
與 `blame.py`（值從哪一類工具的輸出來）要用**同一份**分類；分兩處寫，一邊改了另一邊沒改，
歸因就會悄悄變（2026-09-24 對抗審查 blame#4、#7、#8）。

名字是四個平台實測到的工具名（`ops/accountability/capture/`），不分大小寫。

## 誠實邊界（改碼請保留）

MCP 工具與自訂工具的名字千變萬化；不認得的歸 `other`——`blame.py` 對 `other` 只做保守的推論
（值出現在它的輸出裡 ⇒ 外部工具輸出，不是事實層）。
"""
from __future__ import annotations

_READ = {"read", "view", "cat", "notebookread", "read_file", "readfile", "open", "bashoutput"}
_WRITE = {"write", "edit", "multiedit", "apply_patch", "notebookedit", "str_replace",
          "create", "patch", "write_file", "replace"}
_SHELL = {"bash", "shell", "exec_command", "local_shell", "powershell", "run_shell_command",
          "shell_command", "exec"}
_AGENT = {"agent", "task", "spawn_agent", "collaborationspawn_agent", "wait_agent",
          "multi_agent_v1wait_agent", "collaborationwait_agent", "subagent", "send_message"}
_SEARCH = {"grep", "glob", "find", "ls", "list", "list_files", "search_files", "codebase_search"}
#: 不會改工作區的工具（它的呼叫期間出現的寫入不可能是它寫的）
READ_ONLY = frozenset({"read", "search", "fetch"})


def tool_kind(tool: str | None) -> str:
    t = (tool or "").lower()
    if t in _READ:
        return "read"
    if t in _WRITE:
        return "write"
    if t in _SHELL:
        return "shell"
    if t in _AGENT:
        return "agent"
    if t in _SEARCH:
        return "search"
    if any(h in t for h in ("fetch", "web", "http", "browse", "url")):
        return "fetch"
    return "other"


# ── where a write tool says it wrote ─────────────────────────────────
import os as _os
import re as _re

#: input keys the four platforms use for the target of a write/edit tool
_PATH_KEYS = ("path", "file_path", "filePath", "filename", "notebook_path", "target_file")
#: apply_patch headers that create or change a file (`*** Delete File:` is not a write)
_PATCH_FILE = _re.compile(r"^\*\*\* (?:Add File|Update File|Move to): (.+?)\s*$", _re.M)
#: `> f`, `>> f`, `&> f`, `tee [-a] f` in one shell segment (best effort; `$VAR`/quoted forms skipped)
_REDIRECT = _re.compile(r"(?:^|[\s;&|])(?:\d?>>?|&>|>\|)\s*([^\s;&|<>()'\"`$]+)")
_TEE = _re.compile(r"\btee\s+(?:-a\s+)?([^\s;&|<>()'\"`$-][^\s;&|<>()'\"`$]*)")
_HEREDOC = _re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?)([^\n]*)\n.*?^\s*\2\s*$", _re.S | _re.M)
_QUOTED = _re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_CD = _re.compile(r"^\s*cd\s+([^\s;&|<>()'\"`$]+)\s*$")


def _shell_targets(cmd: str) -> list[str]:
    """Redirect/tee targets, each made relative to the `cd` in effect for its segment."""
    # a heredoc body is data (`>` in Python or Markdown is not a write); keep its opening line
    cmd = _HEREDOC.sub(lambda m: "<<HEREDOC" + m.group(3), cmd)
    cmd = _QUOTED.sub("''", cmd)               # `python -c "print('a > b')"`, `grep "tee x"`
    out: list[str] = []
    cwd = ""
    for line in cmd.splitlines():
        for seg in _re.split(r"&&|\|\||;", line):
            m = _CD.match(seg)
            if m:
                cwd = _os.path.join(cwd, m.group(1)) if cwd else m.group(1)
                continue
            if "(" in seg or ")" in seg:      # a subshell: its `cd` does not carry over; skip it
                continue
            for t in [x.group(1) for x in _REDIRECT.finditer(seg)] + \
                     [x.group(1) for x in _TEE.finditer(seg)]:
                out.append(_os.path.join(cwd, t) if cwd and not t.startswith(("/", "~")) else t)
    return out


def claimed_write_paths(tool: str | None, tool_input: object) -> list[str]:
    """The paths a write/edit tool (or a shell redirect) names in its input, as given.
    This is what the agent *asked* to write; the workspace scan is what actually changed inside
    the project. Used only to notice writes that land outside the project root. Writes made from
    inside a program (`python -c "open('../x','w')"`) are not seen."""
    kind = tool_kind(tool)
    out: list[str] = []
    if not isinstance(tool_input, dict):
        return out
    if kind == "write":
        for k in _PATH_KEYS:
            v = tool_input.get(k)
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
        # Codex: {"command": <patch>}; OpenCode: {"patchText": <patch>}; others: input/patch
        for k in ("input", "patch", "patchText", "command", "content"):
            v = tool_input.get(k)
            if isinstance(v, list):
                v = "\n".join(str(x) for x in v)
            if isinstance(v, str) and "*** Begin Patch" in v:
                out += [m.group(1) for m in _PATCH_FILE.finditer(v)]
    elif kind == "shell":
        cmd = tool_input.get("command") or tool_input.get("cmd")
        if isinstance(cmd, list):
            cmd = " ".join(str(x) for x in cmd)
        if isinstance(cmd, str):
            out += _shell_targets(cmd)
    seen: list[str] = []
    for p in out:
        if p not in seen and p not in ("&1", "&2") and not p.startswith(("&", "/dev/", "/proc/")):
            seen.append(p)
    return seen[:20]


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(_os.sep) + _os.sep)


#: credential-looking places outside a project, beyond workspace.SECRET_PATTERNS
_SECRET_EXTRA = ("*/.aws/*", "*/.kube/*", "*/.gnupg/*", "*/.docker/config.json", "*/.config/gh/*",
                 "*/.claude/.credentials.json", "*/.codex/auth.json", "*secret*", "*token*",
                 "*password*", "*/.ssh/*")
TEMP_PREFIXES = ("/tmp/", "/var/tmp/", "/private/tmp/", "/private/var/folders/", "/var/folders/",
                 "/dev/shm/")
TEMP_MARK = "[temp] "


def _ups(rel: str) -> int:
    return sum(1 for x in rel.split(_os.sep) if x == "..")


def outside_paths(paths: list[str], root: "_os.PathLike[str] | str",
                  cwd: "_os.PathLike[str] | str | None" = None) -> list[str]:
    """The ones that land outside `root` (relative paths against `cwd`, else `root`), in a display
    form that does not spread the machine's layout around: `../answer.txt` next to the project,
    `~/…` under HOME, `…/dir/name` for anything farther, a placeholder for credential-looking paths,
    and a `[temp] ` mark for scratch folders. Inside as written counts as inside even through a
    symlink (the person linked it there); outside as written counts as outside unless it resolves
    back into the project."""
    import fnmatch
    from .workspace import SECRET_PATTERNS
    root_s = _os.path.normpath(_os.fspath(root))
    base = _os.fspath(cwd) if cwd else root_s
    real_root = _os.path.realpath(root_s)
    parent = _os.path.dirname(root_s)
    homes = {h for h in (_os.path.expanduser("~"), _os.path.realpath(_os.path.expanduser("~")))
             if h and h != "/"}
    tmpdir = _os.environ.get("TMPDIR")
    temps = TEMP_PREFIXES + tuple(t.rstrip("/") + "/" for t in (tmpdir, _os.path.realpath(tmpdir or "/"))
                                  if tmpdir) + tuple(h + "/.cache/" for h in homes) + \
        tuple(h + "/.npm/" for h in homes)
    pats = tuple("*/" + x.removeprefix("**/") for x in SECRET_PATTERNS) + _SECRET_EXTRA
    out: list[str] = []
    for p in paths:
        full = _os.path.normpath(_os.path.join(base, _os.path.expanduser(p)))
        if _under(full, root_s) or _under(full, real_root):
            continue
        if _under(_os.path.realpath(full), real_root):
            continue
        rel = _os.path.relpath(full, root_s)
        low = full.lower()
        home = next((h for h in homes if _under(full, h)), None)
        if any(fnmatch.fnmatch(low, x.lower()) for x in pats):
            shown = "<credential-looking path outside the project>"
        elif full.startswith(temps) and not _under(full, parent) and not home:
            shown = TEMP_MARK + full
        elif _ups(rel) == 1:
            shown = rel
        elif home:
            shown = "~" + full[len(home):]
        elif _ups(rel) == 2:
            shown = rel
        else:
            shown = "…/" + "/".join(full.split(_os.sep)[-2:])
        if shown not in out:
            out.append(shown[:200])
    return out


def is_temp(shown: str) -> bool:
    """Scratch space an agent routinely writes to: counted in the note, not listed one by one."""
    return shown.startswith(TEMP_MARK)
