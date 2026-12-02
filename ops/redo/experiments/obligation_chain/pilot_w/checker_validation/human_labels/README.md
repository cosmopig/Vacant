# human_labels/：名稱與實情不符

**這個目錄名叫 human_labels，但裡面的 60 筆標記不是人做的。** 實情：交辦方 session 的模型（Claude）約 50 秒內逐筆判讀，再用腳本依類別寫出標記與理由（60 筆共 11 種理由句）。沒有人工標記，也沒有經過第二位判讀者複核。目錄名不改，以免打斷既有引用。作業順序見 `decisions/conclusions/CONCLUSION_20261201_OBLIGATION_CHAIN_PILOT_V_POSTHOC_NOTE_01.md` 第 1 節「作業順序（揭露）」。

## 哪些部分可以機械重現、哪些是單一模型的判讀

- **可機械重現（不需判讀）**：
  - 60 筆抽樣本身（`replay_pilot_v.py`，seed 固定）。
  - 「49 筆是格式項目（P-UNITS-FORMAT）引用草稿來源的 `Times:` 標頭行」。
  - 另有 6 筆是彙整項目引用 index 的 `As of:` 標頭，1 筆是狀態項目引用 `As of:` 標頭。
  - 這些只看判定項目與被引用行的文字就算得出。重現（在 `ops/redo/experiments/obligation_chain/` 下）：

    ```
    python3 pilot_w/checker_validation/replay_pilot_v.py --out /tmp/replay_chk
    python3 -c "import json,collections; S=[json.loads(l) for l in open('/tmp/replay_chk/replay_sample.jsonl')]; print(len(S), collections.Counter((s['predicate'], s['cited_text'].split(':')[0]) for s in S if s['cited_text'].split(':')[0] in ('Times','As of')))"
    ```

  - 預期輸出：`60`、`('time_format_confirmed','Times'): 49`、`('ledger_index_cited_per_stage','As of'): 6`、`('status_checked_as_of_cutoff','As of'): 1`。2026-12-02 重跑過，抽樣與已提交的 `replay/replay_sample.jsonl` 逐筆相同。
- **單一模型的判讀**：A／B／C 的歸類（A 3、B 1、C 56），以及「政策措辭要的行與模型自然會選的行不同」這個讀法。判準（`CRITERIA.md`）是事先寫好的，但套用判準的只有一個模型，沒有複核。

## 待辦

若之後要把這份標記當成論文或對外的證據，需要真人或第二個獨立模型照 `CRITERIA.md` 重新判讀，並報告一致率。目前只能當作描述性的初步判讀。
