"""把 `runs/` 掃成機器可讀索引＋人讀說明（round457）。

## 這支在架構裡承重什麼

`runs/` 已經長到 315 個項目、1000 多個檔、113 MB。裡面混著三種完全不同性質的
東西，而**目錄名看不出是哪一種**：

  1. 真的跑過模型、進得了統計的 run（44 個有 `summary.json`）
  2. 冒煙／探針／被殺掉的半成品（有 `calls.jsonl` 沒 `summary.json`）
  3. 迴圈每一輪寫下的重算工作目錄 `_analysis_r*`（132 個）——**那是衍生物，
     不是證據**；它們會隨著分析工具改版而變，拿它當原始資料就是把結論
     餵回給自己

沒有索引的時候，任何人（包含 agent）要回答「支撐 X 的原始資料在哪、那個 run
跑完沒、用的是哪一版題庫」只能全盤掃描，而且**很容易把 (3) 當成 (1)**。
本檔產生的 `runs/INDEX.json` 就是為了讓這個分類不必靠記憶。

紀律沿用 `examples/build_archive_index.py`（E 系列檔案庫索引）那一套：

  - **只讀不寫**。除了 `runs/INDEX.json` 與 `runs/INDEX.md`，一個位元組都不動。
    這支是**編目**不是清理：不刪、不搬、不改任何資料檔。
  - **逐檔 sha256**。索引本身要能被驗；資料被動過就對不上。
  - **索引不准比資料樂觀**（`examples/verdicts.py` 的教訓）。所以
    `kind` 會誠實地把冒煙／中止／衍生分析標出來，`record_spec` 會誠實地
    寫「G 系列的 run 目錄**不是** RECORD_SPEC 包」，`headline` 挑不出
    專屬裁決時標 `—` 而不拿別人的裁決來充數。
  - **零網路、零模型呼叫**。全部從磁碟與 `git log` 導出。
  - **可重跑、無時間戳**。輸出裡沒有任何 wall-clock 欄位，所以同一份資料
    重跑必然逐位元組相同；`--check` 就是靠這個做迴歸。

## MBPP+ 的私有性

`.vacant-private/evalplus/MbppPlus-v0.2.0.jsonl.gz` 是**不轉散布**的官方包
（`.gitignore` 第 18 行 `.vacant-private/` 擋住整個目錄）。索引裡只記
**路徑字串、`vacant_network/codebench.py` 裡的 sha256 釘值、378 這個題數**，
不含任何一個位元組的題目內容，也不去讀它的內容。

## 用法

    python ops/gain/build_runs_index.py              # 產生兩份索引
    python ops/gain/build_runs_index.py --check      # 重算並比對，不寫檔
    python ops/gain/build_runs_index.py --out DIR    # 寫到別處（測試用）
"""
from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePath
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs"

# ── 分類規則（寫死在這裡，不從目錄名猜第二次）────────────────────────
#
# kind 的值域刻意只有六個，因為索引的用途是「這東西能不能當證據」，
# 不是把每個目錄講清楚。更細的性質放 subkind，不影響判讀。
# ⚠ real_run 的判準是「真跑過模型、資料留得住」，**不是「長得像 gain_run」**。
#   gain_run 版面（summary.json＋rows.jsonl）與 cell-grid 版面（reconcile.json＋
#   cells.jsonl，一格一個目錄）都算，差別記在 subkind。
KIND_REAL = "real_run"      # 真跑過模型、資料留得住
KIND_SMOKE = "smoke"        # 冒煙／探針／量具檢查——不進統計
KIND_ABORTED = "aborted"    # 發射過但沒收官（被殺、掛掉、或只剩 calls/notes）
KIND_ANALYSIS = "analysis"  # 事後重算的工作目錄——衍生物，不是證據
KIND_REPLAY = "replay"      # 離線重放產物
KIND_OTHER = "other"        # B 層掃描、展件抓圖、唯讀快照……

# 名字裡出現這些字＝診斷用途，即使有 summary.json 也不算證據級 run。
_SMOKE_TOKENS = ("smoke", "probe", "_test")

# RECORD_SPEC §1 的必要項。G 系列 run **沒有**用這個 layout，
# 索引要把這件事講出來而不是靜靜跳過。
RECORD_SPEC_REQUIRED = ("manifest.json", "ledger_events.jsonl",
                        "chain_verify.txt", "anomalies.md", "SHA256SUMS")

# 裁決檔的檔名特徵。headline 只從這些檔的標題**逐字抄**，不自己造句。
# 除了 DECISION_*，收官結論也可能寫成 CONCLUSION_* / FINDINGS_*——round457 首版
# 只掃 DECISION_*，於是 `g_r444_conform_mbpp` 的收官（寫在 CONCLUSION_ 裡）整份被漏掉。
_VERDICT_FILENAME_RE = re.compile(
    r"(FABLE_AUDIT|INDEPENDENT_AUDIT|_AUDIT|WRAPUP|SETTLEMENT|VERDICT|KILL)", re.I)
_VERDICT_PREFIXES = ("CONCLUSION_", "FINDINGS_")

#: 掃描時要跳過的目錄名（任一層命中就跳過）。
#: `.git` 是版控內部；`.claude` 底下是 agent 的 worktree／session 工作目錄
#: （`.gitignore` 有它）——那是**同一個 repo 的另一個 checkout**，掃進來會讓
#: 索引記到別人機器上不存在的路徑。
_EXCLUDED_DIRS = frozenset({".git", ".claude", ".venv", "node_modules"})
# PREREG／CRITERION 是**量測之前**寫的判準，不是裁決。混進來會讓索引把
# 「我們打算怎麼判」講成「判決是什麼」——正是索引最不該犯的錯。
_NOT_A_VERDICT_RE = re.compile(r"(PREREG|CRITERION)", re.I)
_ROUND_TOKEN_RE = re.compile(r"^g_(r\d+[a-z]?)", re.I)
_FILENAME_ROUND_RE = re.compile(r"^[A-Z]+_(\d{8})_R?(\d+)")
_RUNS_PATH_RE = re.compile(r"runs/([A-Za-z0-9_]+)")
# 「開頭」＝標題＋前言＋**第一個小節**（也就是第二個 `##` 之前的全部）。
#
# 為什麼是第二個而不是第一個：這個專題的裁決檔把「資料：runs/<run>」寫在兩個
# 位置之一——前言裡（R440T_E3_WRAPUP、R516），或第一個小節「獨立重算」的開頭
# （R440X 就是這樣，`runs/g_r445_conform_mbpp_ext` 在第 8 行、第一個 `##` 在第 6 行）。
# 界線劃在第一個 `##` 會漏掉後者；劃在第二個 `##` 兩種都收得到，而且仍然擋得住
# 「內文第 84 行順帶提一句」那種（R440T_E3_WRAPUP 的 §二 在第 24 行就開始了）。
_SECTION_RE = re.compile(r"^##\s", re.M)


def _verdict_class(fname: str) -> int:
    """裁決檔的份量。同樣點名這個 run 時，用它決定誰才是「這個 run 的裁決」。

    純比新舊會挑錯：`g_r441_gemma_only_mbpp_b`（E1）的三份文件裡，最新的
    R519 是在稽核 round518 的天花板宣稱（只是**用到**這個 run），真正收官它的
    是較早的 R516；`g_r445_conform_mbpp_ext` 的 R440X 獨立稽核也會輸給同日
    但輪次號較大的自我收官結論。所以先比份量再比新舊。
    """
    if re.search(r"INTERIM", fname, re.I):
        return 0                                    # 期中，不是收官
    if re.search(r"(SETTLEMENT|WRAPUP|FINAL)", fname, re.I):
        return 3                                    # 收官裁決
    if re.search(r"(FABLE_AUDIT|INDEPENDENT_AUDIT)", fname, re.I):
        return 2                                    # 獨立稽核（另一雙眼睛）
    return 1                                        # 其餘裁決／結論


def _opening_of(text: str) -> str:
    """取「這份文件在裁決誰」的宣告區：第二個 `##` 之前的全部。

    不足兩個小節的文件，整份就是宣告區（但設 8000 字上限，免得一份沒分節的
    長文把每個 run 都掃進來）。
    """
    hits = list(_SECTION_RE.finditer(text))
    return text[:hits[1].start()] if len(hits) >= 2 else text[:8000]


_DATE_IN_NAME_RE = re.compile(r"(20\d{2})(\d{2})(\d{2})")

_TEXT_SUFFIXES = {".jsonl", ".json", ".txt", ".md", ".py", ".log", ".ndjson",
                  ".html", ".csv", ".sh", ".out", ""}


# ── 檔案層 ──────────────────────────────────────────────────────────
def _hash_and_count(path: Path) -> tuple[str, int, int | None]:
    """回傳 (sha256, bytes, lines)。二進位檔不數行（lines=None）。"""
    h = hashlib.sha256()
    size = 0
    newlines = 0
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
            newlines += chunk.count(b"\n")
    lines: int | None = newlines
    if path.suffix.lower() not in _TEXT_SUFFIXES:
        lines = None
    return h.hexdigest(), size, lines


def _scan_files(d: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(d.rglob("*")):
        if not p.is_file():
            continue
        sha, size, lines = _hash_and_count(p)
        out.append({"name": p.relative_to(d).as_posix(),
                    "bytes": size, "sha256": sha, "lines": lines})
    return out


def _first_json_line(p: Path) -> dict[str, Any] | None:
    try:
        with p.open() as fh:
            for line in fh:
                line = line.strip()
                if line:
                    return json.loads(line)
    except (OSError, ValueError):
        return None
    return None


def _count_lines(p: Path) -> int:
    n = 0
    try:
        with p.open("rb") as fh:
            while chunk := fh.read(1 << 20):
                n += chunk.count(b"\n")
    except OSError:
        return 0
    return n


# ── 日期 ────────────────────────────────────────────────────────────
def _git_first_seen(repo: Path) -> dict[str, str]:
    """一次 git log 掃出每個 runs/ 子項目**最早被加進版控**的日期。

    為什麼不用 mtime：worktree 是 checkout 出來的，全部檔案的 mtime 都是
    checkout 當下——那個數字完全沒有資訊。git 的加入時間才是穩定的。
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "log", "--reverse", "--diff-filter=A",
             "--format=%x00%aI", "--name-only", "--", "runs/"],
            capture_output=True, text=True, timeout=180, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return {}
    first: dict[str, str] = {}
    date = ""
    for line in out.splitlines():
        if line.startswith("\x00"):
            date = line[1:].strip()
            continue
        line = line.strip()
        if not line.startswith("runs/") or not date:
            continue
        top = line.split("/", 2)[1] if line.count("/") >= 1 else ""
        if top and top not in first:
            first[top] = date[:10]
    return first


def _date_for(d: Path, summary: dict[str, Any] | None,
              git_first: dict[str, str]) -> tuple[str | None, str]:
    m = _DATE_IN_NAME_RE.search(d.name)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}", "run_name"
    for fn in ("rows.jsonl", "calls.jsonl", "notes.jsonl"):
        rec = _first_json_line(d / fn)
        if rec and isinstance(rec.get("ts_ms"), (int, float)):
            ts = _dt.datetime.fromtimestamp(rec["ts_ms"] / 1000.0,
                                            tz=_dt.timezone.utc)
            return ts.date().isoformat(), f"{fn}:ts_ms"
    if d.name in git_first:
        return git_first[d.name], "git_first_commit"
    return None, "unknown"


# ── 題庫 ────────────────────────────────────────────────────────────
def _load_banks() -> dict[str, Any]:
    """讀三個 LCB 題庫的 task_id 與中繼資料。只讀 repo 內的檔案。"""
    banks: dict[str, Any] = {}
    for v in ("v1", "v2", "v3"):
        p = ROOT / f"ops/gain/data/lcb_bank_{v}.jsonl"
        if not p.exists():
            continue
        recs = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        banks[v] = {"path": p.relative_to(ROOT).as_posix(), "records": recs,
                    "ids": {r["task_id"] for r in recs}}
    return banks


def _codebench_pins() -> dict[str, Any]:
    """從 `vacant_network/codebench.py` 抄釘值——**不 import**，避免把 runtime 帶進來。

    這裡刻意用文字解析而非 import：索引要能在沒裝 cryptography 的環境跑，
    而且釘值本來就該是「原始碼裡寫死的那個字串」，不是某次執行的結果。
    """
    src = (ROOT / "vacant_network/codebench.py").read_text()

    def grab(name: str) -> str | None:
        m = re.search(rf'^{name}\s*=\s*"([^"]+)"', src, re.M)
        if m:
            return m.group(1)
        # 有些釘值寫成括號換行（`NAME = (\n    "…")`），單行 regex 抓不到。
        # 抓不到就回 None 會讓索引默默少一格釘值——那正是索引最不該犯的錯。
        m = re.search(rf'^{name}\s*=\s*\(\s*"([^"]+)"\s*\)', src, re.M)
        return m.group(1) if m else None

    def grab_int(name: str) -> int | None:
        m = re.search(rf"^{name}\s*=\s*(\d+)", src, re.M)
        return int(m.group(1)) if m else None

    def grab_families() -> list[str]:
        m = re.search(r"_FAMILY_BUILDERS:.*?\{(.*?)\}", src, re.S)
        return re.findall(r'"([a-z_]+)":', m.group(1)) if m else []

    return {
        "evalplus_sha256": grab("EVALPLUS_MBPP_PLUS_SHA256"),
        "evalplus_count": grab_int("EVALPLUS_MBPP_PLUS_COUNT"),
        "evalplus_path": grab("EVALPLUS_DEFAULT_PATH"),
        "humanevalplus_sha256": grab("EVALPLUS_HUMANEVAL_PLUS_SHA256"),
        "humanevalplus_count": grab_int("EVALPLUS_HUMANEVAL_PLUS_COUNT"),
        "humanevalplus_path": grab("EVALPLUS_HUMANEVAL_DEFAULT_PATH"),
        "lcb": {v: {"sha256": grab(f"LCB_BANK_{v.upper()}_SHA256"),
                    "count": grab_int(f"LCB_BANK_{v.upper()}_COUNT")}
                for v in ("v1", "v2", "v3")},
        "builtin_families": grab_families(),
    }


def _known_bad() -> dict[str, list[str]]:
    """從 `ops/gain/check_bank_precision.py` 抄 KNOWN_BAD（同樣不 import）。"""
    p = ROOT / "ops/gain/check_bank_precision.py"
    if not p.exists():
        return {}
    m = re.search(r"^KNOWN_BAD = \{(.*?)\}\n", p.read_text(), re.M | re.S)
    if not m:
        return {}
    out: dict[str, list[str]] = {}
    for key, body in re.findall(r'"(\w+)":\s*\{([^}]*)\}', m.group(1)):
        out[key] = sorted(re.findall(r'"([^"]+)"', body))
    return out


def _humaneval_exclusions() -> dict[str, str]:
    """從 `ops/gain/gain_run.py` 抄 `GAIN_HUMANEVAL_EXCLUSIONS`（同樣不 import）。

    這 8 題是 HumanEval+ 的**已知壞題**——壞在沙箱信封而不是題目本身，
    但對索引來說是同一件事：`164 − 8 = 156`，任何引用 HumanEval+ 分母的人
    都要先看到這 8 個 task_id 與逐題理由，否則會拿 164 當分母。
    """
    p = ROOT / "ops/gain/gain_run.py"
    if not p.exists():
        return {}
    m = re.search(r"^GAIN_HUMANEVAL_EXCLUSIONS = \{(.*?)^\}", p.read_text(),
                  re.M | re.S)
    if not m:
        return {}
    return dict(re.findall(r'"([^"]+)":\s*"([^"]*)"', m.group(1)))


def _bank_for_run(d: Path, banks: dict[str, Any]) -> dict[str, Any]:
    """從 rows.jsonl 的 task_id 前綴推題庫；LCB 再用集合包含關係定版本。

    集合比對而非相信名字：`g_r449_eq5_lcb2` 這種名字只是人取的，
    真正的證據是「這個 run 碰過的 189 個 task_id 全部落在 v3 裡」。
    """
    rows = d / "rows.jsonl"
    if not rows.exists():
        # cell-grid 版面（R535）把逐格一列寫在 `cells.jsonl`。少了這一句，
        # 題庫欄會是 `no_rows`——那是「沒資料」，不是「沒有題庫」。
        if (d / "cells.jsonl").exists():
            rows = d / "cells.jsonl"
        else:
            return {"family": None, "version": None, "match": "no_rows",
                    "n_task_ids": 0, "candidates": []}
    ids: set[str] = set()
    fams: set[str] = set()
    with rows.open() as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                t = json.loads(line).get("task_id", "")
            except ValueError:
                continue
            if not t:
                continue
            ids.add(t)
            fams.add("mbppplus" if t.startswith("mbppplus_")
                     else "humanevalplus" if t.startswith("humanevalplus_")
                     else "lcb" if t.startswith("lcb_") else "other")
    if not fams:
        return {"family": None, "version": None, "match": "no_task_ids",
                "n_task_ids": 0, "candidates": []}
    family = fams.pop() if len(fams) == 1 else "mixed"
    info: dict[str, Any] = {"family": family, "version": None,
                            "n_task_ids": len(ids), "candidates": []}
    if family != "lcb":
        # MBPP+ 與 HumanEval+ 各只有一個版本（sha256 釘死），沒有版本歧義。
        info["version"] = {"mbppplus": "MbppPlus-v0.2.0",
                           "humanevalplus": "HumanEvalPlus-v0.1.10"}.get(family)
        info["match"] = "by_task_id_prefix"
        return info
    lcb_ids = {i for i in ids if i.startswith("lcb_")}
    meta_p = d / "meta.json"
    if meta_p.exists():
        try:
            meta = json.loads(meta_p.read_text())
        except ValueError:
            meta = {}
        bank_name = PurePath(str(meta.get("bank", ""))).name
        m = re.fullmatch(r"lcb_bank_(v[123])\.jsonl", bank_name)
        if m and m.group(1) in banks:
            v = m.group(1)
            repo_bank = ROOT / banks[v]["path"]
            got = hashlib.sha256(repo_bank.read_bytes()).hexdigest()
            if meta.get("bank_sha256") == got:
                info["version"] = v
                info["match"] = "meta_bank_sha256"
                return info
    cands = [v for v in ("v1", "v2", "v3")
             if v in banks and lcb_ids <= banks[v]["ids"]]
    info["candidates"] = cands
    if not cands:
        info["match"] = "no_bank_contains_these_ids"
    elif len(cands) == 1:
        info["version"] = cands[0]
        info["match"] = ("exact" if lcb_ids == banks[cands[0]]["ids"]
                         else "subset")
    else:
        # v1 ⊂ v2，所以小庫優先＝最強的可證陳述。題數不足以分辨時照實說。
        info["version"] = cands[0]
        info["match"] = ("exact" if lcb_ids == banks[cands[0]]["ids"]
                         else "ambiguous_subset")
    return info


# ── 裁決檔 ──────────────────────────────────────────────────────────
def _decision_texts() -> list[dict[str, Any]]:
    """掃判準／裁決檔（2026-09-18 起住在 `decisions/`，本函式用 `rglob` 所以搬家免改）。

    四種前綴都要掃：`DECISION_` 之外，收官結論也可能寫成 `CONCLUSION_`／
    `FINDINGS_`，事前判準寫成 `CRITERION_`。只掃 `DECISION_` 會漏掉整份收官
    （round457 首版就是這樣把 `g_r444_conform_mbpp` 的收官結論漏掉的）。

    每份記三段文字：`title`（第一行）、`opening`（第一個 `##` 之前的前言，
    也就是「這份文件在裁決誰」的宣告）、`text`（全文，只用來做交叉引用）。
    """
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pat in ("DECISION*.md", "CONCLUSION*.md", "CRITERION*.md",
                "FINDINGS*.md"):
        for p in sorted(ROOT.rglob(pat)):
            # ⚠ `.claude/worktrees/*` 是**別的 agent 的 git worktree**（整份 repo 的
            #   另一個 checkout）。掃進去的話同一份裁決會出現兩次，而且第二份的路徑
            #   在別人的機器上根本不存在 ⇒ 索引變成機器相依的東西，`--check` 也會
            #   隨「現在有沒有人開著 worktree」而紅。排除的是 checkout 不是內容：
            #   worktree 裡的裁決檔，本體在根目錄那一份已經掃到了。
            #   ⚠ 判斷一定要用**相對 ROOT 的路徑**。用絕對路徑的 `p.parts` 會在
            #   「產生器自己就跑在 worktree 裡」的時候把**全部**裁決檔排除掉——
            #   worktree 的絕對路徑本身就含 `.claude`／`worktrees`，於是每個
            #   `decision_refs` 都變成空的、每個 `headline` 都變成 `—`，而
            #   `--check` 在那個 worktree 裡照樣說 OK（它比的是自己算的兩份）。
            #   索引不會報錯，只會**安靜地少講**——正是索引最不該犯的錯。
            rel_parts = p.relative_to(ROOT).parts
            if _EXCLUDED_DIRS & set(rel_parts) or "runs" in rel_parts:
                continue
            rel = p.relative_to(ROOT).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            try:
                text = p.read_text()
            except (OSError, UnicodeDecodeError):
                continue
            title = next((ln.lstrip("#").strip()
                          for ln in text.splitlines() if ln.strip()), "")
            opening = _opening_of(text)
            out.append({"rel": rel, "title": title, "opening": opening,
                        "text": text,
                        "is_verdict": bool(
                            (_VERDICT_FILENAME_RE.search(p.name)
                             or p.name.startswith(_VERDICT_PREFIXES))
                            and not _NOT_A_VERDICT_RE.search(p.name)),
                        "runs_in_opening": set(
                            _RUNS_PATH_RE.findall(opening))})
    return sorted(out, key=lambda d: d["rel"])


def _verdict_sort_key(rel: str) -> tuple[str, int]:
    """裁決檔的新舊：先比檔名日期，再比輪次號。"""
    m = _FILENAME_ROUND_RE.search(Path(rel).name)
    return (m.group(1), int(m.group(2))) if m else ("", 0)


def _refs_and_headline(name: str, decisions: list[dict[str, Any]],
                       run_names: set[str]) -> dict[str, Any]:
    """挑出「這個 run 的裁決是哪一份」，並把挑法與落選理由記錄下來。

    **首版的教訓（round457 稽核抓到）**：原本只要求「裁決檔內文提到這個 run」，
    於是 `g_r444_conform_mbpp` 被配到 `..._R440T_E3_WRAPUP.md`——那份是 r443／E3
    的收官，第 84 行只寫了一句「若 CONFORM 實跑顯示…」的前瞻假設。**被順帶提到
    不等於被裁決。** 所以現在有一道硬門檻：

      門檻：run 必須被該檔的**標題或前言**（第一個 `##` 之前）點名——完整目錄名，
            或標題裡的輪次號（`R440X：r445 的獨立稽核` 就是這樣點名 r445 的；
            該檔的完整目錄名落在第一個 `##` 之後一行）。輪次號只在它唯一對應
            一個 run 時才算數（`r441`／`r461` 各對到多個目錄，一律要完整名）。
            這個專題的裁決檔一律在前言寫 `資料：runs/<run>`，那就是它的對象宣告。

    過了門檻之後還要證明「這份文件的對象是**這一個** run」，二選一即可：
      (a) 標題裡就有 run 名（`…殺掉 g_r442_ononly_20260901`）；或
      (b) 宣告區只點名了這一個 run 目錄（唯一對象）。
    兩條都不成立＝那份文件的對象是別人或是併庫後的集合體，**不硬配**：
    headline 標 `—`、`headline_source` 記 `no_settlement_decision`，
    該檔改列進 `related_settlements` 讓讀者自己去看。
    （`g_r444_conform_mbpp` 就落在這裡：唯一過門檻的是 r444+r445 併庫 371 題的
    收官結論，r444 只是其中一個 stratum，沒有專門收官它的檔。）

    合格者之間的排序（由強到弱，全部可複查）：
      標題含 run 名 → 檔名輪次號相符 → 份量（`_verdict_class`：收官 > 獨立稽核
      > 其餘 > 期中）→ 日期／輪次較新。
    headline 一律是該檔標題**逐字**複製，不改寫、不摘要。
    """
    refs = sorted(d["rel"] for d in decisions if name in d["text"])
    verdicts = sorted((d["rel"] for d in decisions
                       if d["is_verdict"] and name in d["text"]),
                      key=_verdict_sort_key)
    by_rel = {d["rel"]: d for d in decisions}

    m = _ROUND_TOKEN_RE.match(name)
    tok = m.group(1).upper() if m else None

    passed = [d for d in decisions if d["is_verdict"] and name in d["opening"]]
    eligible: list[tuple[Any, ...]] = []
    related: list[str] = []
    why: dict[str, str] = {}
    for d in passed:
        in_title = name in d["title"]
        tok_hit = bool(tok and re.search(rf"_{tok}[A-Z]?_", Path(d["rel"]).name))
        # 宣告區點名的目錄裡，真的是 run 的有哪些。`runs/_analysis_r446`
        # 這種是分析工作目錄不是 run（R446 稽核檔就同時點了它與 g_r446_eq5_mbpp），
        # 算進去會讓「唯一對象」誤判成「多重對象」。
        named = {r for r in d["runs_in_opening"] if r in run_names}
        sole = named == {name}
        if in_title or sole:
            eligible.append((in_title, tok_hit,
                             _verdict_class(Path(d["rel"]).name),
                             _verdict_sort_key(d["rel"]), d["rel"]))
            why[d["rel"]] = "named_in_title" if in_title else "sole_subject_of_opening"
        else:
            related.append(d["rel"])

    out: dict[str, Any] = {
        "decision_refs": refs,
        "verdict_decisions": verdicts,
        "related_settlements": sorted(related),
    }
    if not eligible:
        out.update({
            "headline": None,
            "headline_from": None,
            "headline_source": ("no_settlement_decision" if related else "none"),
            "headline_candidates": [],
            "headline_note": (
                "沒有專門收官這個 run 的裁決檔。過了「標題／前言點名」門檻的只有 "
                + "、".join(sorted(related))
                + "，但那份的對象是別的 run 或併庫後的集合體，**不硬配**。"
                if related else
                "沒有任何裁決檔在標題或前言點名這個 run 目錄。"),
        })
        return out
    eligible.sort()
    rel = eligible[-1][-1]
    src = why[rel]
    out.update({
        "headline": by_rel[rel]["title"],
        "headline_from": rel,
        "headline_source": src,
        "headline_candidates": sorted(r[-1] for r in eligible),
        "headline_note": (
            None if len(eligible) == 1 else
            "宣告區點名這個 run 的裁決檔不只一份（見 headline_candidates）；"
            "依「標題點名 → 檔名輪次號相符 → 份量（收官>獨立稽核>其餘>期中）"
            "→ 較新」挑出這一份。"),
    })
    return out

# ── run 分類 ────────────────────────────────────────────────────────
def _classify(d: Path, summary: dict[str, Any] | None,
              n_rows: int) -> tuple[str, str]:
    n = d.name
    if n.startswith("_analysis") or n.startswith("analysis_"):
        return KIND_ANALYSIS, "loop_round_recompute"
    if n == "_replay" or n.startswith("_replay"):
        return KIND_REPLAY, "offline_replay"
    if n.startswith("blayer_"):
        return KIND_OTHER, "blayer_scan"
    if re.match(r"^s\d+[a-z]?(_|$)", n):
        return KIND_OTHER, "exhibit_scan"
    if n.endswith("_snap"):
        return KIND_OTHER, "readonly_snapshot"
    is_g = n.startswith("g_") or (d / "calls.jsonl").exists() \
        or (d / "notes.jsonl").exists()
    if any(tok in n for tok in _SMOKE_TOKENS):
        return KIND_SMOKE, "probe_or_smoke"
    if summary is not None and n_rows > 0:
        return KIND_REAL, "gain_run"
    # R535 的版面不是 gain_run：它沒有頂層 `summary.json`／`rows.jsonl`，
    # 一格一個目錄，收官對帳寫在 `reconcile.json`、逐格摘要寫在 `cells.jsonl`。
    # 只認 gain_run 的版面 ⇒ 它會被標成 `other/unclassified`，而它是真跑過模型、
    # 360 格零 void 的證據級 run。索引的用途是「這東西能不能當證據」，
    # 把證據標成 unclassified 正是它最不該犯的錯，所以這裡按**資料的形狀**認。
    if (d / "reconcile.json").exists() and (d / "cells.jsonl").exists() \
            and any(d.glob("scores_*.json")):
        return KIND_REAL, "cell_grid_run"
    # `vacant run` 的相容性矩陣（2026-09-19 的五 agent × 兩格 × 兩次）又是第三種
    # 版面：沒有 `summary.json`／`rows.jsonl`／`scores_*.json`，一格一個目錄住在
    # `cells/`，彙整寫在 `matrix.json`，收據驗證輸出另外落盤。它**真跑過模型**
    # （每格 `requests_seen` 4–6 通，wire 原始位元組都在），所以同 R535 那一條的
    # 理由：按資料的形狀認，不要把證據標成 unclassified。
    # ⚠ 三個條件要**同時**成立才算——`matrix.json` 這個檔名太通用，
    #   單看它會把別人的彙整檔誤判成 run。
    if (d / "matrix.json").exists() and (d / "cells").is_dir() \
            and any(d.glob("receipts_verify.*")):
        return KIND_REAL, "agent_matrix_run"
    if summary is not None:
        # 有 summary 沒 rows＝收官寫了但一列都沒產出（例如 n=0 或全 void）。
        return KIND_ABORTED, "summary_without_rows"
    if is_g:
        return KIND_ABORTED, "no_summary"
    if (d / "twin_index.json").exists():
        return _classify_twin(d)
    return KIND_OTHER, "unclassified"


def _classify_twin(d: Path) -> tuple[str, str]:
    """展件（`ops/exhibit/twin/`）那一種 run 根目錄的分類。

    它的形狀與 G 實驗不同——沒有頂層的 `summary.json`／`rows.jsonl`，
    而是 `twin_index.json` ＋ 一格一個 `runs/<cell_id>/`。照原本的規則它會掉進
    `unclassified` ⇒ `other`，而 `other` 的說明是「B 層掃描、展件抓圖、唯讀快照」。

    ⚠ **那會讓真跑過模型的批在索引上被低報。** CLAUDE.md 把這份索引定成
    「要引用任何 run 之前先讀的那一份」，所以索引比實際樂觀固然糟，
    **比實際悲觀一樣糟**——它會讓下一個人以為沒有這份證據。

    判準與別處一致：**看 `requests_seen`，不看名字也不看宣告**
    （`twin/pack.py` 的 `evidence_level` 是同一條 fail-closed 規則）。
    兩臂任一格有通數 ⇒ 真跑；全部 0 通 ⇒ 那是 `--fixture` 的機制自檢，
    **不是模型證據**，留在 `other`。
    """
    try:
        idx = json.loads((d / "twin_index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return KIND_OTHER, "twin_index_unreadable"
    calls = 0
    for cell in idx.get("cells") or []:
        for arm in (cell.get("arms") or {}).values():
            calls += int(arm.get("requests_seen") or 0)
    if calls > 0:
        return KIND_REAL, "twin_exhibit_run"
    return KIND_OTHER, "twin_exhibit_fixture_zero_model"


def _record_spec_state(files: list[dict[str, Any]]) -> dict[str, Any]:
    names = {f["name"] for f in files}
    present = [x for x in RECORD_SPEC_REQUIRED if x in names]
    return {"required_present": present,
            "required_missing": [x for x in RECORD_SPEC_REQUIRED
                                 if x not in names],
            "is_record_spec_pack": len(present) == len(RECORD_SPEC_REQUIRED)}


def _backend_for_run(name: str) -> dict[str, Any]:
    """從 `runs/<name>.{endpoint,backend.json,backend_meta.json}` 三個散檔讀後端。

    為什麼要進索引：R529 的四集跑在**兩台不同 LM Studio 版本**的機器上
    （1003 的 0.4.24 與 1004 的 0.4.17），配對比較在塊內同一台、但跨塊的
    絕對值可能混版本差（R529 §九-5）。這件事只寫在裁決檔裡，索引不記就等於
    要讀索引的人自己去猜 run 跑在哪台——而 `runs/` 裡明明有這三個散檔。

    `declared` 底下的東西（`lmstudio_version` 等）是**人的宣稱不是量測**
    （backend_meta 自己這樣寫：runner 查證不到），所以 key 名照抄 `declared`，
    不攤平成看起來像實測的欄位。
    """
    out: dict[str, Any] = {"endpoint": None, "slot_host": None,
                           "server_model": None, "declared": None,
                           "sidecars": []}
    ep = RUNS / f"{name}.endpoint"
    if ep.exists():
        out["endpoint"] = ep.read_text().strip() or None
        out["sidecars"].append(ep.name)
    bj = RUNS / f"{name}.backend.json"
    if bj.exists():
        out["sidecars"].append(bj.name)
        try:
            data = json.loads(bj.read_text()).get("data") or []
            out["server_model"] = data[0].get("id") if data else None
        except (ValueError, AttributeError, IndexError):
            pass
    bm = RUNS / f"{name}.backend_meta.json"
    if bm.exists():
        out["sidecars"].append(bm.name)
        try:
            meta = json.loads(bm.read_text())
        except ValueError:
            meta = {}
        out["endpoint"] = meta.get("endpoint") or out["endpoint"]
        out["slot_host"] = meta.get("slot_host")
        out["slot_id"] = meta.get("slot_id")
        out["declared"] = meta.get("declared")
    return out


def _arm_stats(summary: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """把 summary.json 的**兩種臂版面**收斂成同一個 (臂名, 逐臂統計)。

    這支在架構裡承重什麼：索引要回答「這個 run 有幾臂、出了幾次 infra_void、
    跑完沒」，而 runner 有兩代版面：

      * `ops/gain/gain_run.py`（:1839-1844）把逐臂統計**直接掛在**
        `summary["arms"]` 底下 —— arm → stats 的 dict。
      * `ops/gain/r530/run_r530.py`（:465、:500）把 `summary["arms"]` 改成
        **臂名清單**，逐臂統計另外放在 `summary["arms_stats"]`。

    只認 dict 版的話，R530 那 12 塊會在 `sorted(arm_map)` 之後對一個 list
    呼叫 `.values()` ⇒ `AttributeError`，整份索引根本產不出來。**這不是「有
    例外就吞掉」的地方**：`arms_stats` 裡有完整的 processed／infra_void，
    list 版該有的資訊一個都不少，吞掉等於讓 R530 在索引裡變成「沒有臂、
    不知道 void」——索引比資料悲觀跟比資料樂觀是同一種說謊。
    """
    arm_map = summary.get("arms")
    if isinstance(arm_map, dict):
        return sorted(arm_map), {k: v for k, v in arm_map.items()
                                 if isinstance(v, dict)}
    names = [a for a in arm_map if isinstance(a, str)] \
        if isinstance(arm_map, list) else []
    stats = summary.get("arms_stats")
    per = {k: v for k, v in stats.items()
           if isinstance(v, dict)} if isinstance(stats, dict) else {}
    return sorted(set(names) | set(per)), per


def build_run_entry(d: Path, banks: dict[str, Any],
                    decisions: list[dict[str, Any]],
                    git_first: dict[str, str],
                    run_names: set[str]) -> dict[str, Any]:
    summary_p = d / "summary.json"
    summary: dict[str, Any] | None = None
    if summary_p.exists():
        try:
            summary = json.loads(summary_p.read_text())
        except ValueError:
            summary = None
    n_rows = _count_lines(d / "rows.jsonl") if (d / "rows.jsonl").exists() else 0
    kind, subkind = _classify(d, summary, n_rows)
    files = _scan_files(d)
    date, date_source = _date_for(d, summary, git_first)
    verdict = _refs_and_headline(d.name, decisions, run_names)

    # rows.jsonl 一列＝一臂上的一題，所以多臂 run 的 n_rows 是各臂相加。
    # 只報總數會讓人以為樣本數比實際大，所以逐臂與去重題數都要出。
    rows_by_arm: dict[str, int] = {}
    task_ids: set[str] = set()
    row_seed: str | None = None
    if (d / "rows.jsonl").exists():
        with (d / "rows.jsonl").open() as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                a = r.get("arm") or "?"
                rows_by_arm[a] = rows_by_arm.get(a, 0) + 1
                if r.get("task_id"):
                    task_ids.add(r["task_id"])
                if row_seed is None:
                    row_seed = r.get("seed")

    arms: list[str] = []
    infra_void: int | None = None
    terminal: bool | None = None
    complete: bool | None = None
    seed: str | None = None
    if summary:
        seed = summary.get("seed")
        arms, arm_map = _arm_stats(summary)
        if arm_map:
            infra_void = sum(int(a.get("infra_void") or 0)
                             for a in arm_map.values())
        terminal = summary.get("run_terminal")
        complete = summary.get("run_complete")
        # 舊版 runner 沒寫 run_terminal／run_complete。**沒寫就是不知道**，
        # 不要拿 all([]) is True 這種東西當成「跑完了」。
        if terminal is None and arm_map and all(
                "terminal" in a for a in arm_map.values()):
            terminal = all(bool(a.get("terminal")) for a in arm_map.values())
        if complete is None and arm_map and all(
                "complete" in a for a in arm_map.values()):
            complete = all(bool(a.get("complete")) for a in arm_map.values())
        # R530 版面的逐臂統計只有 processed／infra_void，完成旗標寫在 run 層級
        # ——而 `run_complete` 它根本沒寫。用 `gain_run.py:1839/1844` 的**同一條
        # 定義**（terminal＝每題都處理過；complete＝再加上零 void）從同樣的數字
        # 補算，不是另立一套判準。少了這一段，R530 的 s1_1003_1 那格
        # 「A-CONF 出了 1 次 infra_void」在索引上會看不出對完成度的影響。
        n_tasks = summary.get("n_tasks")
        if arm_map and isinstance(n_tasks, int) and all(
                isinstance(a.get("processed"), int) for a in arm_map.values()):
            all_processed = all(a["processed"] == n_tasks
                                for a in arm_map.values())
            if terminal is None:
                terminal = all_processed
            if complete is None:
                complete = all_processed and all(
                    int(a.get("infra_void") or 0) == 0
                    for a in arm_map.values())
    # ── cell-grid 版面（R535）：同樣的欄位，換一個來源算 ─────────────────
    # ⚠ 這一段**不是**在替它造一份假的 summary.json：`cells.jsonl` 是驅動逐格
    #   落盤的原件，`reconcile.json` 是收官對帳的原件。少了這一段，索引會把一個
    #   360 格零 void 的 run 印成「n=0、臂＝—、跑到底＝—」，比資料悲觀得離譜。
    if summary is None and (d / "cells.jsonl").exists():
        grid: list[dict[str, Any]] = []
        for line in (d / "cells.jsonl").read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                grid.append(json.loads(line))
            except ValueError:
                continue
        if grid:
            n_rows = len(grid)
            for r in grid:
                a = r.get("arm") or "?"
                rows_by_arm[a] = rows_by_arm.get(a, 0) + 1
                if r.get("task_id"):
                    task_ids.add(r["task_id"])
            infra_void = sum(1 for r in grid if r.get("infra_void"))
            terminal = all(r.get("cell_status") is not None for r in grid)
            rec_p = d / "reconcile.json"
            if rec_p.exists():
                try:
                    rec = json.loads(rec_p.read_text())
                except ValueError:
                    rec = {}
                # `verdict == "OK"` 的定義就是「360 格每格都有一列或明寫
                # void」，與 gain_run 的 run_complete 同義，但它是**對帳器**
                # 寫的，不是 runner 自己說的。
                terminal = rec.get("verdict") == "OK"
                complete = (rec.get("verdict") == "OK" and infra_void == 0)

    if seed is None:
        seed = row_seed
    if not arms:
        arms = sorted(k for k in rows_by_arm if k != "?")

    # R530 的 runner 把同一份東西寫成 `runner_git_info`（`run_r530.py:498`）。
    # 只認舊 key ⇒ 那 12 塊的 runner sha 在索引裡整排是 null，而「這份資料是
    # 哪個 commit 跑出來的」正是索引存在的理由之一。
    runner_git = ((summary or {}).get("runner_git")
                  or (summary or {}).get("runner_git_info") or {})
    if not isinstance(runner_git, dict):
        runner_git = {}
    return {
        "name": d.name,
        "kind": kind,
        "subkind": subkind,
        "date": date,
        "date_source": date_source,
        "seed": seed,
        "backend": _backend_for_run(d.name),
        "bank": _bank_for_run(d, banks),
        "arms": arms,
        "n_rows": n_rows,
        "n_rows_by_arm": dict(sorted(rows_by_arm.items())),
        "n_distinct_task_ids": len(task_ids),
        "terminal": terminal,
        "complete": complete,
        "infra_void": infra_void,
        "runner_git": {"sha": runner_git.get("sha"),
                       "dirty": runner_git.get("dirty"),
                       "branch": runner_git.get("branch")},
        "n_files": len(files),
        "bytes": sum(f["bytes"] for f in files),
        "files": files,
        "record_spec": _record_spec_state(files),
        **verdict,
    }


# ── banks / logs 區塊 ───────────────────────────────────────────────
def build_banks(banks: dict[str, Any], runs: list[dict[str, Any]]) -> dict[str, Any]:
    pins = _codebench_pins()
    kb = _known_bad()
    kb_ids = sorted(set(kb.get("lcb", [])) | set(kb.get("lcb2", [])))
    he_excl = _humaneval_exclusions()

    probe: dict[str, set[str]] = {}
    for fn, key in (("lcb_probe_solutions.json", "v1v2"),
                    ("lcb_v3_probe_solutions.json", "v3")):
        p = ROOT / "ops/gain/data" / fn
        probe[key] = set(json.loads(p.read_text())) if p.exists() else set()

    lcb_out: dict[str, Any] = {}
    for v, b in banks.items():
        p = ROOT / b["path"]
        sha, size, _ = _hash_and_count(p)
        recs = b["records"]
        dates = sorted(r["contest_date"] for r in recs if r.get("contest_date"))
        nums = sorted(int(i.split("_")[1]) for i in b["ids"]
                      if i.split("_")[-1].isdigit())
        diff: dict[str, int] = {}
        for r in recs:
            diff[r.get("difficulty", "?")] = diff.get(r.get("difficulty", "?"), 0) + 1
        pin = pins["lcb"].get(v, {})
        refs = probe["v3"] if v == "v3" else probe["v1v2"]
        used = sorted(r["name"] for r in runs
                      if r["bank"].get("family") == "lcb"
                      and r["bank"].get("version") == v)
        amb = sorted(r["name"] for r in runs
                     if r["bank"].get("family") == "lcb"
                     and v in (r["bank"].get("candidates") or [])
                     and r["bank"].get("version") != v)
        lcb_out[v] = {
            "path": b["path"],
            "sha256": sha,
            "sha256_pin_in_codebench": pin.get("sha256"),
            "sha256_matches_pin": sha == pin.get("sha256"),
            "bytes": size,
            "n_tasks": len(recs),
            "n_tasks_pin_in_codebench": pin.get("count"),
            "task_id_range": [f"lcb_{nums[0]}", f"lcb_{nums[-1]}"] if nums else None,
            "contest_date_window": [dates[0], dates[-1]] if dates else None,
            "n_with_contest_date": len(dates),
            "difficulty": dict(sorted(diff.items())),
            "platform": sorted({r.get("platform", "?") for r in recs}),
            "probe_solutions": {
                "file": ("ops/gain/data/lcb_v3_probe_solutions.json" if v == "v3"
                         else "ops/gain/data/lcb_probe_solutions.json"),
                "n_with_reference_solution": len(refs & b["ids"]),
                "coverage": round(len(refs & b["ids"]) / len(b["ids"]), 4)
                if b["ids"] else None,
            },
            "known_bad_task_ids": sorted(set(kb_ids) & b["ids"]),
            "known_bad_source": "ops/gain/check_bank_precision.py::KNOWN_BAD",
            "used_by_runs": used,
            "also_consistent_with_runs": amb,
        }

    ids = {v: b["ids"] for v, b in banks.items()}
    relations = {}
    if "v1" in ids and "v2" in ids:
        relations["v1_subset_of_v2"] = ids["v1"] <= ids["v2"]
    if "v2" in ids and "v3" in ids:
        relations["v2_v3_overlap"] = len(ids["v2"] & ids["v3"])
        relations["v2_union_v3"] = len(ids["v2"] | ids["v3"])

    return {
        "lcb": lcb_out,
        "lcb_relations": relations,
        "lcb_caveat_v3": (
            "v3 的 contest_date 全部不晚於 2024-08-10，**不能**宣稱晚於訓練截止；"
            "污染風險比 v1/v2 高（R460 C3 判定，vacant_network/codebench.py 有同一句）。"),
        "mbpp_plus": {
            "path": pins["evalplus_path"],
            "private": True,
            "redistributed": False,
            "gitignored_by": ".gitignore 的 `.vacant-private/`",
            "sha256_pin_in_codebench": pins["evalplus_sha256"],
            "n_tasks_pin_in_codebench": pins["evalplus_count"],
            "verified_against_real_file": "2026-09-07（round457）本機實測 shasum "
                                          "與釘值逐字相同",
            "note": ("官方 EvalPlus MBPP+ v0.2.0 包。索引**只記路徑與 codebench.py "
                     "裡的釘值**，不讀內容、不複製、不進版控。要驗就在本機比對 "
                     "sha256（`vacant_network/codebench.py::EvalPlusMBPPLoader` 是 fail-closed 的）。"
                     "刻意不記「這個 checkout 有沒有這個檔」——那是環境屬性不是資料屬性，"
                     "寫進去會讓索引在不同 checkout 之間漂掉。"),
        },
        "humaneval_plus": {
            "path": pins["humanevalplus_path"],
            "private": True,
            "redistributed": False,
            "gitignored_by": ".gitignore 的 `.vacant-private/`",
            "sha256_pin_in_codebench": pins["humanevalplus_sha256"],
            "n_tasks_pin_in_codebench": pins["humanevalplus_count"],
            "n_tasks_excluded": len(he_excl),
            "n_tasks_usable": (pins["humanevalplus_count"] - len(he_excl))
            if pins["humanevalplus_count"] is not None else None,
            "excluded_task_ids": dict(sorted(he_excl.items())),
            "excluded_source": "ops/gain/gain_run.py::GAIN_HUMANEVAL_EXCLUSIONS",
            "used_by_runs": sorted(r["name"] for r in runs
                                   if r["bank"].get("family") == "humanevalplus"),
            "note": ("官方 EvalPlus HumanEval+ v0.1.10 包（R529 起的第三個真來源）。"
                     "與 MBPP+ 同樣**私有、不轉散布**，索引只記路徑與 "
                     "`vacant_network/codebench.py` 裡的釘值，不讀內容、不進版控。"
                     "**分母是 156 不是 164**：8 題被沙箱信封排除（3 題連 visible_check "
                     "都過不了＝那些題根本沒有出貨閘門、4 題超出 128 MiB 記憶體信封、"
                     "`HumanEval/15` 是本輪自訂的 2× 時間餘裕門檻，寫在資料之前）。"
                     "排除是在**看到結果之前**定的，但它仍然是一個本專題自訂的門檻，"
                     "引用 HumanEval+ 的數字時要一起講。"),
        },
        "codebench_builtin_families": {
            "source": "vacant_network/codebench.py::_FAMILY_BUILDERS",
            "families": pins["builtin_families"],
            "note": ("程序生成的六坑型族，題目**不落盤**——由 seed:family:idx 決定性生成，"
                     "task_id = sha256('codebench:seed:family:idx')[:16]。"
                     "沒有題庫檔可以 hash，重現靠 seed。"),
        },
    }


def build_logs(runs: list[dict[str, Any]], top_files: list[dict[str, Any]]
               ) -> dict[str, Any]:
    launcher = sorted(f["name"] for f in top_files
                      if f["name"].endswith((".launch.log", ".backend.json",
                                             ".log", ".verdict.json")))
    return {
        "kinds": [
            {"kind": "run 資料檔",
             "what": "rows.jsonl / calls.jsonl / notes.jsonl / receipts_*.ndjson"
                     " / receipts_*.pub.json / summary.json",
             "mac_repo": "runs/<run>/",
             "vacant_dev": "~/vacant/Vacant/runs/<run>/",
             "tracked_in_git": True,
             "note": "Mac repo 的 runs/ 全部進版控（HEAD 1043 檔）。"
                     "calls.jsonl 是最大宗（單檔可到 11 MB），但也已在版控內。"},
            {"kind": "launcher log",
             "what": "*.launch.log / *.log / *.backend.json / *.verdict.json",
             "mac_repo": "runs/ 頂層（部分）",
             "vacant_dev": "~/vacant/Vacant/runs/ 頂層（全部）",
             "tracked_in_git": True,
             "note": "**同步不完整**：最新幾個 run 的 launcher log 只在 vacant-dev，"
                     "Mac repo 沒有——見 not_mirrored_to_mac。"},
            {"kind": "迴圈 iteration log",
             "what": "iter-NNNN.log（每輪一支）",
             "mac_repo": "（不存在）",
             "vacant_dev": "~/vacant/logs/iter-*.log",
             "tracked_in_git": False,
             "note": "6352 支，佔 ~/vacant/logs/ 364 MB 的絕大部分。"
                     "只在 vacant-dev，沒有備份，沒有保留政策。"},
            {"kind": "localagent 呼叫側錄",
             "what": "localagent-N.jsonl",
             "mac_repo": "（不存在）",
             "vacant_dev": "~/vacant/logs/localagent-*.jsonl",
             "tracked_in_git": False,
             "note": "104 支。同上：只在 vacant-dev。"},
            {"kind": "發射前探針",
             "what": "*_probe_N.json（conform / eq5_lcb2 / eq5_lcb3 / eq5_seed2 …）",
             "mac_repo": "（不存在）",
             "vacant_dev": "~/vacant/logs/*_probe_*.json",
             "tracked_in_git": False,
             "note": "每次發射前對後端打的三通探針。是「這個 run 發射時後端活著」"
                     "的唯一證據，但沒進版控。"},
            {"kind": "分析工作目錄",
             "what": "_analysis_r*/（CRITERION.md、重算 json/txt、SELFTEST）",
             "mac_repo": "runs/_analysis_r*/",
             "vacant_dev": "~/vacant/Vacant/runs/_analysis_r*/",
             "tracked_in_git": True,
             "note": "衍生物。不是原始資料，不可當證據引用。"},
        ],
        "vacant_dev": {
            "host": "user1@100.124.254.83（vacant-dev）",
            "runs_dir": "~/vacant/Vacant/runs/",
            "runs_entries": 329,
            "runs_bytes_human": "1.7G",
            "logs_dir": "~/vacant/logs/",
            "logs_files": 6514,
            "logs_bytes_human": "364M",
            "logs_time_window": "2026-08-15 → 2026-09-06",
            "listing_method": "ssh 唯讀 `ls`（2026-09-07 本輪實測）",
        },
        "mac_repo": {
            "runs_dir": "runs/",
            "entries": len(runs) + len(top_files),
            "dirs": len(runs),
            "top_level_files": len(top_files),
            "all_tracked_in_git": True,
        },
        "not_mirrored_to_mac": [
            "_analysis_r503/", "_preliminary/", "off_probe_n60_20260902b/",
            "s1_smoke/",
            "g_r448_eq5_mbpp_seed2.launch.log",
            "g_r448_eq5_mbpp_seed2.backend.json",
            "g_r449_eq5_lcb2.launch.log", "g_r449_eq5_lcb2.backend.json",
            "g_r449c_eq5_lcb3.launch.log", "g_r449c_eq5_lcb3.backend.json",
            "g_r461_lcb3_three_arm.launch.log",
            "s13_main.log", "s13_reload.log", "s13_selftest.log",
        ],
        "not_mirrored_note": (
            "vacant-dev 有 329 個項目、Mac repo 有 315 個，差的 14 個列在上面。"
            "**最近四個被稽核過的 run（r448／r449／r449c／r461）的 launcher log "
            "與 backend.json 只存在於 vacant-dev**——那是「發射時用的是哪個後端」"
            "的唯一紀錄，掉了就補不回來。"),
        "retention": (
            "沒有任何自動保留／輪替政策。Mac repo 這一側靠 git 保存（runs/ 全數"
            "進版控，113 MB）；vacant-dev 那一側（~/vacant/logs/ 364 MB、"
            "runs/ 1.7 G）**沒有備份**，機器沒了就沒了。要保留 iteration log 與"
            "發射探針，得另外做一次搬運——本輪只做編目，不動任何檔案。"),
        "launcher_files_in_mac_repo": launcher,
    }


# ── 組裝 ────────────────────────────────────────────────────────────
def build_index() -> dict[str, Any]:
    banks = _load_banks()
    decisions = _decision_texts()
    git_first = _git_first_seen(ROOT)

    dirs = sorted((p for p in RUNS.iterdir() if p.is_dir()),
                  key=lambda p: p.name)
    # 「這份裁決的前言只點名一個 run」要判得準，就得先知道哪些字串真的是 run
    # 目錄——裁決文裡的 `runs/_analysis_r446` 不是 run，不能讓它污染唯一性判定。
    # 「這份裁決的宣告區只點名一個 run」要判得準，就得先知道哪些目錄真的是 run。
    # `_analysis_*`／`_replay` 是衍生工作目錄，裁決檔常常順手引用它們，
    # 算進「對象」會讓唯一性判定失效。
    run_names = {p.name for p in dirs
                 if not p.name.startswith(("_analysis", "analysis_", "_replay"))}
    runs = [build_run_entry(d, banks, decisions, git_first, run_names)
            for d in dirs]

    top_files = []
    for p in sorted(RUNS.iterdir()):
        if not p.is_file() or p.name in ("INDEX.json", "INDEX.md"):
            continue
        sha, size, lines = _hash_and_count(p)
        top_files.append({"name": p.name, "bytes": size,
                          "sha256": sha, "lines": lines})

    by_kind: dict[str, int] = {}
    for r in runs:
        by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1

    return {
        "schema_version": 1,
        "generated_by": "ops/gain/build_runs_index.py",
        "regenerate": "python ops/gain/build_runs_index.py",
        "verify": "python ops/gain/build_runs_index.py --check",
        "record_spec": "docs/RECORD_SPEC.md",
        "sibling_indexers": ["examples/build_archive_index.py（E 系列檔案庫）",
                             "examples/verdicts.py（裁決單一真相來源）"],
        "discipline": [
            "只讀不寫：除了 runs/INDEX.{json,md}，一個資料位元組都不動。",
            "逐檔 sha256，索引本身可被驗。",
            "索引不准比資料樂觀：冒煙／中止／衍生分析都照實標。",
            "輸出無時間戳，同資料重跑必然逐位元組相同。",
            "零網路、零模型呼叫。",
        ],
        "caveat_import_rename": (
            "**`runs/` 底下的腳本與紀錄引用的是舊的 import 名 `vacant.*`／路徑 "
            "`vacant/`。** 2026-09-19（0.8.0）套件改名為 `vacant_network`，但這裡"
            "**刻意不改**：歸檔的驅動腳本是「當時實際下了什麼指令」的證據，事後改寫"
            "等於讓紀錄描述一個沒下過的指令（同預註冊逐塊指令那條紀律）。"
            "**代價寫在這裡，不要假裝沒有**：`runs/s3_v1_analyze.py`、"
            "`runs/s7b_interact_dom.py` 這類腳本照抄會 `ModuleNotFoundError: "
            "No module named 'vacant'`——自己把 `vacant.` 換成 `vacant_network.` 即可。"
            "同一條理由也適用於 `decisions/**` 與 "
            "`docs/paper_2026-09-14/source_manifest.json` 釘住的那幾份。"),
        "caveat_record_spec": (
            "G 系列 run 目錄（`g_*`）**不是** RECORD_SPEC §1 的證據包——它們沒有 "
            "manifest.json / ledger_events.jsonl / chain_verify.txt / anomalies.md / "
            "SHA256SUMS，用的是 gain_run.py 自己的 summary.json + rows/calls/notes 版面。"
            "符合 RECORD_SPEC 的只有 `blayer_*` 那幾個 B 層掃描。每個目錄的 "
            "`record_spec` 欄位逐項列出缺哪些。"),
        "counts": {
            "entries": len(runs) + len(top_files),
            "dirs": len(runs),
            "top_level_files": len(top_files),
            "dirs_with_summary_json": sum(
                1 for r in runs
                if any(f["name"] == "summary.json" for f in r["files"])),
            "by_kind": dict(sorted(by_kind.items())),
            "total_bytes": (sum(r["bytes"] for r in runs)
                            + sum(f["bytes"] for f in top_files)),
        },
        "runs": runs,
        "top_level_files": top_files,
        "banks": build_banks(banks, runs),
        "logs": build_logs(runs, top_files),
    }


# ── 人讀說明 ────────────────────────────────────────────────────────
_AUDITED = ("g_r441_gemma_only_mbpp_b", "g_r442_ononly_20260901",
            "g_r443_gemma_lcb", "g_r444_conform_mbpp",
            "g_r445_conform_mbpp_ext", "g_r446_eq5_mbpp",
            "g_r447_conform_lcb2", "g_r448_eq5_mbpp_seed2",
            "g_r449_eq5_lcb2", "g_r449c_eq5_lcb3",
            "g_r461_lcb3_three_arm", "g_r461_off_gate_lcb3")


#: **成組跑、成組裁決**的兩批（R529 跨題庫收官、R460R 對 R460 的三次同題複製）。
#:
#: 為什麼要明表：這 55 個目錄每一個都被獨立稽核過，但稽核的單位是**整批**——
#: 裁決檔的宣告區寫的是 `runs/g_r529_*` 這種 glob，不是 37 個目錄名，所以
#: `_refs_and_headline` 兩道關卡都過不了、`headline` 一律是 `—`。
#: 而 `headline` 是 `—` 的 `real_run` 預設會掉進「跑完但沒被獨立稽核」那一節。
#:
#: 索引不准比資料樂觀（`verdicts.py` 的教訓），但**也不准比資料悲觀**：
#: 把已收官的 55 塊講成「沒複核過」，讀索引的人會以為證據比實際少。
#: 所以這裡用明表把「這一批的裁決是哪一份」寫死，並且在那一節裡逐字寫出
#: 「一個裁決管 N 塊」這件事本身——不讓「有裁決」被誤讀成「每塊各有一份裁決」。
_GROUPED_RUNS: list[dict[str, Any]] = [
    {
        "key": "R529",
        "title": "R529 跨題庫收官（37 塊、716 題、三臂）",
        # ⚠ 值是**相對 repo 根的路徑**（2026-09-18 起裁決檔住在 `decisions/`），
        #   不是 basename——下面 `../{...}` 直接接這個字串當連結。顯示文字另外取
        #   `Path(...).name`，所以表格上看到的仍是檔名。
        "decision": "decisions/DECISION_20260912_R529_FABLE_AUDIT_CROSS_BANK.md",
        "prereg": "decisions/DECISION_20260911_R529_CROSS_BANK_PREREG.md",
        "headline": "R529 收官稽核（Fable，2026-09-12）：跨題庫之下，"
                    "H-MIX 贏單發、不贏重抽",
        "intro": [
            "一次發射 37 塊，**四個互斥題目集**、三臂（OFF 單發／CONFORM 重抽不回饋／",
            "HMIX 回饋迴圈）、每塊 20 題。合起來 716 題 × 3 臂 ＝ 2,148 列，`infra_void` 0。",
            "",
            "**哪些是證據**：37 塊全部是 `real_run`、全部 `跑到底`＋`零 void`，",
            "配對檢定的單位是**題**不是塊（716 個 task_id），塊只是排程單位。",
            "**不可以**把 37 塊當成 37 個獨立樣本，也**不可以**把四集的點估計平均成一個數",
            "（裁決 §三 宣稱句第三句寫死：主指標未成立 ⇒ 逐集照實列）。",
            "四集裡 `lcb3_medium` 與 `lcb3_hard` 是**同一個來源的難度切片**，真來源＝3。",
        ],
        "sets": [
            ("lcb3_medium", "g_r529_lcb3m_", "LCB v3 medium 135 題"),
            ("lcb3_hard", "g_r529_lcb3h_", "LCB v3 hard 54 題"),
            ("humanevalplus", "g_r529_hep_", "HumanEval+ 156/164 題（8 題排除，見 §題庫）"),
            ("mbppplus", "g_r529_mbpp_", "MBPP+ 371 題"),
        ],
    },
    {
        "key": "R460R",
        "title": "R460R 五次同題複製（30 塊、六臂）",
        # 2026-09-13：收官裁決檔存在了（r1–r3 在本文、r4／r5 在同一檔的 §八 補記）。
        # 在此之前這裡是 `None`，理由寫在舊註解裡：寫一個不存在的 DECISION 檔名
        # 會讓索引憑空生出一份裁決。現在反過來——檔案在了還寫 `None`，
        # 索引就會比資料**悲觀**（「收官還沒寫」是假的），同樣是說謊。
        "decision": "decisions/DECISION_20260912_R460R_FABLE_AUDIT_REPLICATIONS.md",
        "prereg": "decisions/DECISION_20260911_R460R_FIVE_REPLICATIONS_PREREG.md",
        # ⚠ 裁決檔的**標題**還停在「三次複製；r4／r5 補跑中」——r4／r5 的收官
        # 在同一份檔案的 §八 補記（2026-09-13）。引用時要指名 §八，
        # 光看標題會以為這批只有三次。
        "headline": "R460R 收官稽核（Fable，2026-09-12；r4／r5 見同檔 §八 補記 2026-09-13）："
                    "五次 Δ_C 同號、**0/5 通過 Holm** ⇒ 逐次照實列",
        "intro": [
            "R460 那 120 題 **原封不動**再跑五次（新 seed），六臂交錯、每塊 20 題、",
            "每次 6 塊。五次合計 30 塊、3,593 列（r1–r4 各 720 列，r5 713 列）。",
            "",
            "**哪些是證據**：30 塊全部是 `real_run`、全部 `跑到底`；r1–r4 `零 void`，",
            "**r5 有 7 列 `infra_void`**（下表 `零 void` 欄因此是 `否`）。",
            "五次是**獨立的 seed，不是獨立的題目**——題目集合五次完全相同（LCB v2 120 題），",
            "所以跑完也只能講「在這 120 題上穩不穩」，**不能講跨題庫**。",
            "預註冊的複製規則是**五次**（§二-2：5/5 同號且 ≥4/5 Holm 顯著才准寫",
            "「複製穩定」）；五次跑齊之後**同號 5/5 成立、Holm 顯著 0/5 不成立**",
            "⇒ 規則落在 **逐次照實列**（§二-3），不准寫「複製穩定」「多數支持」，",
            "也不准寫「複製失敗」「效果消失」「等價」（禁令 4）。",
            "",
            "**r5 那 7 列 `infra_void` 的來源**（2026-09-13 01:44Z 的後端事故，不是 runner 的錯）：",
            "1004 上模型崩潰後走 JIT 重載、TTL 1 小時、每小時 :07 卸載，於是",
            "`gain_run` 的四次重試全部撞在同一個窗口裡——`notes.jsonl` 逐筆寫著",
            "`HTTP 400 Failed to load model \"gemma-4-12b-it-qat\"`（5 列）與 `HTTP 500`（2 列）。",
            "出事的是 `a3`／`b1`／`b2` 三塊（2／3／2 列），逐臂 `OFF` 1、`CONFORM` 3、",
            "`OFF5` 2、`HMIX` 1、`HPI`／`HOC` 各 0 ⇒ 六臂分母變成 119／117／118／120／120／119，",
            "主指標（HMIX−CONFORM）的 **complete-case 分母是 116 不是 120**。",
            "作廢列照鐵律 3 落盤在 `notes.jsonl`、**不寫進 `rows.jsonl`**，",
            "所以「rows 少了 7 列」與「有 7 次 infra_void」是同一件事的兩面，不是資料遺失。",
            "同一批事故的機制說明見 R529 稽核 §十一。",
        ],
        "sets": [
            ("rep1", "g_r460r1_", "第 1 次複製"),
            ("rep2", "g_r460r2_", "第 2 次複製"),
            ("rep3", "g_r460r3_", "第 3 次複製"),
            ("rep4", "g_r460r4_", "第 4 次複製（1004 獨占三串、零共租）"),
            ("rep5", "g_r460r5_", "第 5 次複製（1004 獨占三串；7 列 infra_void）"),
        ],
    },
]

_GROUPED_PREFIXES = tuple(s[1] for g in _GROUPED_RUNS for s in g["sets"])


def _bank_label(b: dict[str, Any]) -> str:
    fam = b.get("family")
    if fam == "lcb":
        v = b.get("version") or "?"
        tag = {"exact": "", "subset": "（子集）",
               "ambiguous_subset": "（子集，版本不可分辨）"}.get(b.get("match"), "")
        return f"lcb {v}{tag}"
    if fam == "mbppplus":
        return "MBPP+ v0.2.0"
    if fam == "humanevalplus":
        return "HumanEval+ v0.1.10"
    return fam or "—"


def _tf(v: bool | None) -> str:
    return "是" if v is True else "否" if v is False else "—"


def _short_headline(h: str | None) -> str:
    if not h:
        return "—"
    return h.replace("|", "／").replace("\n", " ")


def render_md(idx: dict[str, Any]) -> str:
    runs = {r["name"]: r for r in idx["runs"]}
    c = idx["counts"]
    L: list[str] = []
    A = L.append

    A("# runs/ 索引（人讀版）")
    A("")
    A("> 這一份由 `ops/gain/build_runs_index.py` 從 `runs/INDEX.json` **同一次執行**")
    A("> 產生。要改內容改產生器，不要手改本檔——手改會在下一次 `--check` 被抓到。")
    A("")
    A(f"`runs/` 共 **{c['entries']}** 個項目："
      f"{c['dirs']} 個目錄 ＋ {c['top_level_files']} 個頂層檔案，"
      f"合計 {c['total_bytes'] / 1e6:.0f} MB。"
      f"其中 **{c['dirs_with_summary_json']} 個目錄有 `summary.json`**。")
    A("")
    A("分類統計：")
    A("")
    A("| kind | 個數 | 意思 |")
    A("|---|---:|---|")
    meaning = {
        KIND_REAL: ("真跑過模型、資料留得住——這些才是證據"
                    "（`gain_run` 是 summary.json＋rows.jsonl；"
                    "`cell_grid_run` 是 reconcile.json＋cells.jsonl；"
                    "`agent_matrix_run` 是 matrix.json＋cells/）"),
        KIND_SMOKE: "冒煙／探針／量具檢查——**不進統計**",
        KIND_ABORTED: "發射過但沒收官（被殺、掛掉、或只有 calls/notes）",
        KIND_ANALYSIS: "迴圈每輪的重算工作目錄——**衍生物，不是證據**",
        KIND_REPLAY: "離線重放產物",
        KIND_OTHER: "B 層掃描、展件抓圖、唯讀快照等",
    }
    for k, n in c["by_kind"].items():
        A(f"| `{k}` | {n} | {meaning.get(k, '')} |")
    A("")
    A("### `INDEX.json` 的形狀（先看這個再寫 parser）")
    A("")
    A("| key | 型別 | 內容 |")
    A("|---|---|---|")
    A("| `counts` | dict | 總數與 `by_kind` |")
    A("| `runs` | **list** | 每個目錄一筆，依 `name` 排序 |")
    A("| `top_level_files` | **list** | `runs/` 頂層的散檔 |")
    A("| `banks` | **dict** | 見 §五；`banks.lcb` 是 dict（key＝`\"v1\"`/`\"v2\"`/`\"v3\"`），**不是 list** |")
    A("| `logs` | dict | `logs.kinds` 是 list，其餘是 dict／str |")
    A("| `caveat_record_spec`、`discipline` | str／list | 讀之前要知道的界線 |")
    A("")

    A("## 一、r441b…r449c、r461 這一段的主 run")
    A("")
    A("這一段是目前**唯一有獨立稽核裁決檔**的那一層。`裁決` 欄逐字抄自該檔標題，")
    A("沒有改寫、沒有摘要。")
    A("")
    A("挑哪一份有兩道關卡（規則全文在 `build_runs_index.py::_refs_and_headline`）：")
    A("")
    A("1. **門檻**：run 目錄名要出現在該檔的**宣告區**——標題、前言、或第一個小節")
    A("   （第二個 `##` 之前），因為裁決檔一律在那裡寫 `資料：runs/<run>`。")
    A("   **被內文順帶提到一句不算。**")
    A("2. **對象**：還要是「標題直接點名」或「宣告區只點名這一個 run」。點名了")
    A("   兩個以上的 run，那份文件的對象就是併庫後的集合體而不是這一個 run。")
    A("")
    A("兩關都過不了就標 `—` 而**不拿別人的裁決來充數**，那份改列進 `INDEX.json` 的")
    A("`related_settlements`。多份都合格時依「標題點名 → 檔名輪次號相符 →")
    A("份量（收官 > 獨立稽核 > 其餘 > 期中）→ 較新」排序，全部候選記在")
    A("`headline_candidates`，選中的理由記在 `headline_source`。")
    A("")
    A("`—` **不是「通過」，是「沒有專門收官它的裁決檔」**——")
    A("`g_r444_conform_mbpp` 就是這樣：唯一點名它的收官是 r444+r445 併庫 371 題那份，")
    A("它在裡面只是兩個 stratum 之一。")
    A("")
    A("| run | 日期 | 題庫 | 臂 | n（列／題） | 跑到底 | 零 void | void | 裁決（逐字抄自 DECISION 標題） |")
    A("|---|---|---|---|---:|---|---|---:|---|")
    for name in _AUDITED:
        r = runs.get(name)
        if not r:
            continue
        src = r["headline_from"]
        if src:
            link = f"[{Path(src).name}](../{src})"
        elif r["related_settlements"]:
            # 沒有專門收官它的檔，但有涵蓋到它的併庫收官——指過去，不冒充。
            link = "（無專屬裁決；相關收官：" + "、".join(
                f"[{Path(x).name}](../{x})" for x in r["related_settlements"]) + "）"
        else:
            link = "—"
        A(f"| `{r['name']}` | {r['date'] or '—'} | {_bank_label(r['bank'])} | "
          f"{'/'.join(r['arms']) or '—'} | "
          f"{r['n_rows']}／{r['n_distinct_task_ids']} | "
          f"{_tf(r['terminal'])} | {_tf(r['complete'])} | "
          f"{r['infra_void'] if r['infra_void'] is not None else '—'} | "
          f"{_short_headline(r['headline'])}<br>{link} |")
    A("")
    A("> `n（列／題）`＝`rows.jsonl` 的列數／去重後的 `task_id` 數。多臂 run 的列數是"
      "**各臂相加**，不是樣本數；配對檢定的 n 要看 `task_id`。逐臂列數在 "
      "`INDEX.json` 的 `n_rows_by_arm`。")
    A("> `跑到底`＝`summary.json` 的 `run_terminal`（每個 task 都被處理過，"
      "**含判成 `infra_void` 的**）；`零 void`＝`run_complete`（`n_void==0` 且"
      "全部處理完）。兩欄不同義：`g_r443_gemma_lcb` 跑到底了但有 4 筆 void，"
      "所以比例類指標的分母要照鐵律 3 扣掉那幾筆。舊版 runner 沒寫 `run_terminal` 的"
      "一律標 `—`——**那是「不知道」，不是「跑完了」**。")
    A("")

    for gi, g in enumerate(_GROUPED_RUNS):
        members = [r for r in idx["runs"]
                   if any(r["name"].startswith(p) for _, p, _ in
                          [(a, b, c) for a, b, c in g["sets"]])]
        if not members:
            continue
        A(f"## {'二三'[gi]}、{g['title']}")
        A("")
        for line in g["intro"]:
            A(line)
        A("")
        if g["decision"]:
            A(f"**裁決**：{g['headline']}"
              f"　[{Path(g['decision']).name}](../{g['decision']})")
        else:
            A(f"**裁決**：{g['headline']}")
        A(f"**預註冊**：[{Path(g['prereg']).name}](../{g['prereg']})")
        A("")
        if g["decision"]:
            A(f"> **一份裁決管 {len(members)} 塊。** 這 {len(members)} 個目錄在 "
              "`INDEX.json` 裡的")
            A("> `headline` 都是 `—`，因為裁決檔的宣告區寫的是 `runs/g_*` 這種 glob")
            A("> 而不是逐個目錄名，`_refs_and_headline` 的兩道關卡故意不認 glob。")
            A("> **`—` 在這一節不代表沒被稽核**（那是 §五 那張表的語意）——它代表")
            A("> **稽核的單位是整批不是單塊**，單塊的數字沒有被任何人逐塊複核過。")
        else:
            A(f"> **這 {len(members)} 塊還沒有收官裁決檔。** `INDEX.json` 裡的 "
              "`headline` 是 `—`，")
            A("> 而這一次 `—` 的意思就是字面意思：**收官還沒寫**。")
            A("> 資料本身跑完了（下表全部 `跑到底`＋`零 void`），判準在發射前凍結於")
            A("> 預註冊，但**把資料變成一句話的那份文件還不存在**。")
            A("> 引用這一批的數字時要一起講這件事——「有資料」不等於「有裁決」。")
        A("")
        A("| 子集 | 塊 | 題（去重） | 列 | 臂 | seed | 跑到底 | 零 void | void | 後端 |")
        A("|---|---:|---:|---:|---|---|---|---|---:|---|")
        for label, prefix, desc in g["sets"]:
            sub = [r for r in members if r["name"].startswith(prefix)]
            if not sub:
                continue
            tids = sum(r["n_distinct_task_ids"] for r in sub)
            rows_n = sum(r["n_rows"] for r in sub)
            voids = [r["infra_void"] for r in sub]
            void_n = sum(v for v in voids if v is not None)
            seeds = sorted({r["seed"] for r in sub if r["seed"]})
            arms = sorted({a for r in sub for a in r["arms"]})
            hosts = sorted({(r.get("backend") or {}).get("slot_host")
                            for r in sub} - {None})
            eps = sorted({(r.get("backend") or {}).get("endpoint")
                          for r in sub} - {None})
            # 沒有 backend_meta 的批（R460R）只有 `.endpoint`，那裡只有 IP：
            # 照抄 IP 而不是印「N 個端點」——後者等於把可查證的東西藏起來。
            ips = sorted({re.sub(r"^https?://([^:/]+).*$", r"\1", e) for e in eps})
            back = "／".join(hosts) if hosts else ("／".join(ips) if ips else "—")
            A(f"| {desc} | {len(sub)} | {tids} | {rows_n} | "
              f"{'/'.join(arms) or '—'} | "
              f"{'、'.join(f'`{s}`' for s in seeds) or '—'} | "
              f"{_tf(all(r['terminal'] is True for r in sub))} | "
              f"{_tf(all(r['complete'] is True for r in sub))} | "
              f"{void_n} | {back} |")
        A("")
        blocks = "、".join(f"`{r['name']}`" for r in members)
        A(f"<details><summary>{len(members)} 個目錄名</summary>")
        A("")
        A(blocks)
        A("")
        A("</details>")
        A("")
        # 後端版本混用：這件事只寫在裁決檔裡，索引不記＝要人自己去猜。
        decl = [(r["name"], (r.get("backend") or {}).get("declared") or {})
                for r in members]
        vers = sorted({d.get("lmstudio_version") for _, d in decl
                       if d.get("lmstudio_version")})
        if len(vers) > 1:
            A(f"> **後端版本混用**：這一批跨 {len(vers)} 個 LM Studio 版本"
              f"（{'、'.join(vers)}）。配對比較在**塊內同一台**，"
              "所以配對差不受影響；但**跨塊的絕對值可能混版本差**。")
            A("> 版本字串來自 `runs/<run>.backend_meta.json` 的 `declared`——"
              "那是**人在該機上執行 `lms version` 的回報，不是 runner 量到的**"
              "（`/v1/models` 與 HTTP header 都不帶版本）。索引照抄 `declared` 這個 key，"
              "不攤平成看起來像實測的欄位。")
            A("")

    A("## 四、其餘的 run：冒煙／探針／中止／未收官")
    A("")
    A("**這一張表裡的東西都不能當證據。** 列出來是為了讓「為什麼 runs/ 有這麼多目錄」")
    A("有個交代，也讓人一眼看出哪些是半成品。")
    A("")
    A("| run | kind | 日期 | 題庫 | n | 有 summary | 說明 |")
    A("|---|---|---|---|---:|---|---|")
    for r in idx["runs"]:
        if r["kind"] not in (KIND_SMOKE, KIND_ABORTED):
            continue
        has_sum = any(f["name"] == "summary.json" for f in r["files"])
        A(f"| `{r['name']}` | `{r['kind']}` | {r['date'] or '—'} | "
          f"{_bank_label(r['bank'])} | {r['n_rows']} | {_tf(has_sum)} | "
          f"{r['subkind']} |")
    A("")

    real_unaudited = [r for r in idx["runs"] if r["kind"] == KIND_REAL
                      and r["name"] not in _AUDITED
                      and not r["name"].startswith(_GROUPED_PREFIXES)]
    if real_unaudited:
        A("## 五、跑完但沒被獨立稽核的 run")
        A("")
        # ⚠ 這一段的前言原本寫死「都是 2026-08 到 09 初的探索期 run」。
        # 2026-09-18 補上 R530（12 塊）與 R532（43 塊）之後那句就不成立了：
        # 它們是有預註冊、跑完、零／低 void 的主線批次，只是收官裁決還沒寫。
        # 把它們講成「探索期」是索引在說謊——而且是最難發現的那種，因為表格
        # 本身是對的。日期範圍改成從資料算，不手寫。
        _dates = sorted(x["date"] for x in real_unaudited if x["date"])
        A("跑過模型、資料留得住，但**不在上面那幾段裡**"
          + (f"（日期跨 {_dates[0]}–{_dates[-1]}）" if _dates else "")
          + "。四種東西混在這張表：")
        A("")
        A("  1. **探索期** run（2026-08 到 09 初）——為了決定下一步怎麼跑而跑的，")
        A("     不是為了得到一個可以拿去講的結論；")
        A("  2. 跑完了、預註冊也在，但**收官裁決檔還沒寫**的批次；")
        A("  3. `subkind` 是 `cell_grid_run` 的——那些**沒有頂層 "
          "`summary.json`／`rows.jsonl`**，")
        A("     一格一個目錄，收官對帳在 `reconcile.json`、逐格摘要在 "
          "`cells.jsonl`（R535 就是這種）；")
        A("  4. `subkind` 是 `agent_matrix_run` 的——`vacant run` 的相容性矩陣，")
        A("     一格一個目錄住在 `cells/`，彙整在 `matrix.json`。**同樣沒有頂層 "
          "`rows.jsonl`**，")
        A("     所以本表的 `列／題`、`跑到底`、`零 void` 三欄對它是 `0／0` 與 `—`")
        A("     ——那是**欄位不適用**，不是「跑了零列」。逐格欄位看它自己的 "
          "`README.md`。")
        A("")
        A("⚠ 索引分不出這幾種：它只看得到「有沒有一份裁決檔在標題或宣告區點名它」。")
        A("**「沒被稽核」不等於「探索期」**——引用第 2 種之前要去讀它自己的預註冊。")
        A("")
        # 塊數從 _GROUPED_RUNS 自己數，不手寫——手寫的數字在補跑進來時會悄悄變假
        # （2026-09-13：R460R 從 18 塊變 30 塊，這一行原本寫死 18）。
        _gcount = {g["key"]: sum(1 for r in idx["runs"]
                                 if r["name"].startswith(tuple(s[1] for s in g["sets"])))
                   for g in _GROUPED_RUNS}
        A("> **"
          + "與 ".join(f"{k} 的 {n} 塊" for k, n in _gcount.items())
          + "不在這張表裡**（§二、§三）。它們的 `headline`")
        A("> 同樣是 `—`，但那是「裁決檔用 glob 點名整批」造成的，不是沒被稽核——")
        A("> 把它們留在這張表會讓索引**比資料悲觀**，讀的人會以為證據比實際少。")
        A("")
        n_unk = sum(1 for r in real_unaudited if r["terminal"] is None)
        n_inc = sum(1 for r in real_unaudited if r["complete"] is False)
        A(f"這 {len(real_unaudited)} 個裡，`跑到底` 有 {n_unk} 個是 `—`"
          "（那個時期的 runner 還沒寫 `run_terminal` 欄位，所以是**不知道**，"
          f"不是跑完了）；`零 void` 是 `否` 的有 {n_inc} 個。")
        A("")
        A("**沒被稽核不等於不成立，也不等於成立——就是沒複核過。** 引用其中任何一個數字，")
        A("都要把這一句一起講出去。")
        A("")
        A("| run | 日期 | 題庫 | 臂 | n（列／題） | 跑到底 | 零 void | void | 提到它的 DECISION | 其中屬裁決檔 |")
        A("|---|---|---|---|---:|---|---|---:|---:|---:|")
        for r in real_unaudited:
            A(f"| `{r['name']}` | {r['date'] or '—'} | {_bank_label(r['bank'])} | "
              f"{'/'.join(r['arms']) or '—'} | "
              f"{r['n_rows']}／{r['n_distinct_task_ids']} | "
              f"{_tf(r['terminal'])} | {_tf(r['complete'])} | "
              f"{r['infra_void'] if r['infra_void'] is not None else '—'} | "
              f"{len(r['decision_refs'])} | {len(r['verdict_decisions'])} |")
        A("")
        A("> `其中屬裁決檔`＝檔名帶 AUDIT／WRAPUP／SETTLEMENT／VERDICT／KILL 的那些"
          "（PREREG／CRITERION 是**量測之前**寫的判準，不算裁決，已排除）。"
          "數字大於 0 只代表「有裁決檔提到它」，不代表那份裁決是在裁決它——"
          "`INDEX.json` 的 `verdict_decisions` 列出是哪幾份，自己打開看。")
        A("")

    n_an = c["by_kind"].get(KIND_ANALYSIS, 0)
    A("## 六、`_analysis_*` 那 %d 個目錄是什麼" % n_an)
    A("")
    A("它們**不是 run，也不是證據**。監控迴圈（`ops/loop.sh` 驅動的每一輪 agent）")
    A("每跑一輪就開一個 `runs/_analysis_r<輪次>/`，把那一輪的重算結果寫進去：")
    A("`off5_vs_off.txt`／`within_run.txt`／`PRIMARY_on_vs_off.txt` 這類配對檢定輸出、")
    A("量測前先 commit 的判準檔 `CRITERION.md`、以及工具自身的 `SELFTEST.txt`。")
    A("算它們的工具在 `ops/gain/replay/`（`paired_ci.py`、`pooled_paired_ci.py`、")
    A("`void_bounds.py`、`token_budget.py` …）。")
    A("")
    A("為什麼要特別講清楚：這些檔的內容**會隨分析工具改版而變**，而且它們的輸入")
    A("就是 `runs/g_*/rows.jsonl`。把 `_analysis_*` 當原始資料引用，等於把自己的")
    A("結論再餵給自己一次。要複核就重跑 `ops/gain/replay/` 的工具、對 `rows.jsonl` 算，")
    A("不要抄 `_analysis_*` 裡的數字。")
    A("")
    A("（`analysis_round455_paired`／`analysis_round522_acurve`／`analysis_round523_audit`／")
    A("`analysis_round525_final_recompute` 是同一類東西，只是命名沒帶底線前綴。）")
    A("")

    A("## 七、題庫")
    A("")
    b = idx["banks"]
    A("> **`INDEX.json` 的 `banks` 是 dict 不是 list。** 下表每一列對應")
    A("> `banks.lcb[\"v1\"|\"v2\"|\"v3\"]`——`banks.lcb` 本身也是 dict，key 是版本字串，")
    A("> 用 `banks.lcb[0]` 會 `KeyError`。同層還有五個非題庫的 key：")
    A("> `banks.lcb_relations`（dict）、`banks.lcb_caveat_v3`（str）、")
    A("> `banks.mbpp_plus`（dict）、`banks.humaneval_plus`（dict）、")
    A("> `banks.codebench_builtin_families`（dict）。")
    A("> 對照之下 `runs` 與 `top_level_files` 是 **list**，`logs.kinds` 也是 list。")
    A("")
    A("| 題庫 | 檔案 | 題數 | sha256 符合 codebench 釘值 | task_id 範圍 | contest_date 區間 | 難度 | 有參考解 | 已知壞題 | 用過它的 run |")
    A("|---|---|---:|---|---|---|---|---|---|---|")
    for v, e in b["lcb"].items():
        rng = "–".join(e["task_id_range"]) if e["task_id_range"] else "—"
        win = " → ".join(x[:10] for x in e["contest_date_window"]) \
            if e["contest_date_window"] else "—"
        diff = "／".join(f"{k} {n}" for k, n in e["difficulty"].items())
        ps = e["probe_solutions"]
        A(f"| **lcb {v}** | `{e['path']}` | {e['n_tasks']} | "
          f"{_tf(e['sha256_matches_pin'])} | {rng} | {win} | {diff} | "
          f"{ps['n_with_reference_solution']}/{e['n_tasks']}"
          f"（{ps['coverage'] * 100:.1f}%） | "
          f"{'、'.join(e['known_bad_task_ids']) or '無'} | "
          f"{'、'.join(f'`{x}`' for x in e['used_by_runs']) or '—'} |")
    mp = b["mbpp_plus"]
    mp_used = sorted(r["name"] for r in idx["runs"]
                     if r["bank"].get("family") == "mbppplus")
    A(f"| **MBPP+ v0.2.0** | `{mp['path']}`（**私有、不轉散布**） | "
      f"{mp['n_tasks_pin_in_codebench']} | 釘值 `{(mp['sha256_pin_in_codebench'] or '')[:16]}…` | "
      f"`mbppplus_*` | — | — | 官方 GT | — | {len(mp_used)} 個 |")
    hp = b["humaneval_plus"]
    A(f"| **HumanEval+ v0.1.10** | `{hp['path']}`（**私有、不轉散布**） | "
      f"{hp['n_tasks_pin_in_codebench']}（**可用 {hp['n_tasks_usable']}**） | "
      f"釘值 `{(hp['sha256_pin_in_codebench'] or '')[:16]}…` | "
      f"`humanevalplus_HumanEval/*` | — | — | 官方 GT | "
      f"**{hp['n_tasks_excluded']} 題排除，見下** | {len(hp['used_by_runs'])} 個 |")
    A("")
    r = b["lcb_relations"]
    A(f"- **版本關係**：v1 ⊂ v2（`{r.get('v1_subset_of_v2')}`）；"
      f"v2 ∩ v3 = {r.get('v2_v3_overlap')} 題、聯集 {r.get('v2_union_v3')} 題"
      "——v3 是刻意造出來的**樣本外**複製集，不是 v2 的超集。")
    A(f"- **v3 的警語**：{b['lcb_caveat_v3']}")
    A(f"- **已知壞題**來源：`{b['lcb'].get('v1', {}).get('known_bad_source', '')}`"
      "（白名單不是消音器：冒出新的照樣 FAIL）。")
    A(f"- **MBPP+ 為什麼不在版控**：{mp['note']}"
      f"（`.gitignore:18` 的 `.vacant-private/` 擋住整個目錄。"
      f"釘值 {mp['verified_against_real_file']}。）"
      "**索引裡不含它的任何一個位元組。**")
    A(f"- **HumanEval+ 的分母是 {hp['n_tasks_usable']} 不是 "
      f"{hp['n_tasks_pin_in_codebench']}**：{hp['n_tasks_excluded']} 題被沙箱信封排除"
      f"（來源 `{hp['excluded_source']}`）。逐題理由：")
    for tid, why in hp["excluded_task_ids"].items():
        A(f"  - `{tid}` — {why}")
    A(f"  {hp['note']}")
    fam = b["codebench_builtin_families"]
    A(f"- **程序生成題族**（`{fam['source']}`）：{'、'.join(fam['families'])}。"
      f"{fam['note']}")
    A("")

    A("## 八、log 在哪、哪些進了版控")
    A("")
    lg = idx["logs"]
    A("| 種類 | 檔名 | Mac repo | vacant-dev | 進 git | 備註 |")
    A("|---|---|---|---|---|---|")
    for k in lg["kinds"]:
        A(f"| {k['kind']} | `{k['what']}` | {k['mac_repo']} | "
          f"{k['vacant_dev']} | {_tf(k['tracked_in_git'])} | {k['note']} |")
    A("")
    dev = lg["vacant_dev"]
    A(f"- **vacant-dev**（`{dev['host']}`）："
      f"`{dev['runs_dir']}` {dev['runs_entries']} 個項目／{dev['runs_bytes_human']}；"
      f"`{dev['logs_dir']}` {dev['logs_files']} 個檔／{dev['logs_bytes_human']}，"
      f"時間跨度 {dev['logs_time_window']}。（{dev['listing_method']}）")
    A(f"- **沒有同步回 Mac 的 {len(lg['not_mirrored_to_mac'])} 個項目**："
      + "、".join(f"`{x}`" for x in lg["not_mirrored_to_mac"]))
    A(f"- {lg['not_mirrored_note']}")
    A(f"- **保留政策**：{lg['retention']}")
    A("")

    A("## 九之前：舊腳本用的是舊 import 名")
    A("")
    A(idx["caveat_import_rename"])
    A("")

    A("## 九、與 RECORD_SPEC 的落差（不要跳過這一節）")
    A("")
    A(idx["caveat_record_spec"])
    A("")
    packs = [r["name"] for r in idx["runs"] if r["record_spec"]["is_record_spec_pack"]]
    A(f"目前符合 RECORD_SPEC §1 全部必要項的目錄：{'、'.join(f'`{x}`' for x in packs) or '無'}。")
    A("")
    return "\n".join(L) + "\n"


# ── CLI ─────────────────────────────────────────────────────────────
def _dump(idx: dict[str, Any]) -> str:
    return json.dumps(idx, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="把 runs/ 掃成索引（只讀，無網路）")
    ap.add_argument("--check", action="store_true",
                    help="重算並與磁碟上的索引比對，不寫檔；不一致 exit 1")
    ap.add_argument("--out", default=None,
                    help="輸出目錄（預設 runs/）")
    args = ap.parse_args(argv)

    idx = build_index()
    js, md = _dump(idx), render_md(idx)
    out = Path(args.out) if args.out else RUNS
    jp, mp = out / "INDEX.json", out / "INDEX.md"

    if args.check:
        bad = False
        for p, new in ((jp, js), (mp, md)):
            old = p.read_text() if p.exists() else ""
            if old != new:
                bad = True
                print(f"DRIFT: {p}", file=sys.stderr)
                for line in list(difflib.unified_diff(
                        old.splitlines(), new.splitlines(),
                        fromfile=f"{p.name} (磁碟)", tofile=f"{p.name} (重算)",
                        lineterm=""))[:60]:
                    print(line, file=sys.stderr)
        if bad:
            print("FAIL：索引與資料不一致。重跑 build_runs_index.py。",
                  file=sys.stderr)
            return 1
        print(f"OK：索引與資料一致（{idx['counts']['dirs']} 個目錄、"
              f"{idx['counts']['dirs_with_summary_json']} 個有 summary.json）")
        return 0

    out.mkdir(parents=True, exist_ok=True)
    jp.write_text(js)
    mp.write_text(md)
    c = idx["counts"]
    print(f"寫入 {jp} 與 {mp}")
    print(f"  {c['entries']} 個項目＝{c['dirs']} 目錄＋{c['top_level_files']} 檔；"
          f"{c['dirs_with_summary_json']} 個有 summary.json")
    print(f"  分類：{c['by_kind']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
