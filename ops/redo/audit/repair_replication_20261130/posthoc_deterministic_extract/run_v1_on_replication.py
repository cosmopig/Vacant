"""把正式批的確定性擷取規則 v1（extract.py／score.py，提交 29f220c8f／f9fbda178）原樣套到獨立複製批。

規則與程式一個字都不改：本檔只在執行時改兩個批次常數——格數 156→160、整份全對的比對預期值
（正式批 L119/F145/A87 → 複製批由決策方自凍結分析輸出逐格重算的 L125/F146/A83，只作比對旗標）。
路徑全由參數給（${D2_PRIVATE} 底下的複製批 roots 與 manifest）。事後描述性分析；不做檢定。
"""
import os, sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[5]
sys.path.insert(0, str(REPO))
from ops.redo.audit.repair_formal_20261129.posthoc_deterministic_extract import extract as EX  # noqa: E402
from ops.redo.audit.repair_formal_20261129.posthoc_deterministic_extract import score as SC  # noqa: E402

N_CELLS = 160
EX.EXPECTED_CELLS = N_CELLS
SC.EXPECTED_CELLS = N_CELLS
SC.EXPECTED_FORMAL_FULL_CORRECT = {"L": 125, "F": 146, "A": 83}

d2 = Path(os.environ["D2_PRIVATE"])
roots = d2 / "repairrepl_roots_20261130"
manifest = d2 / "realrev_repl_20261129/materials_repl_v2/final/manifest.json"
priv = d2 / "posthoc_det_extract_repl_20261130"
out = HERE.parent
rc = EX.main(["--private-root", str(roots), "--manifest", str(manifest),
              "--private-out", str(priv / "extract_v1.jsonl"), "--summary-out", str(out / "extract_v1_summary.json")])
if rc:
    raise SystemExit(rc)
raise SystemExit(SC.main(["--private-root", str(roots), "--manifest", str(manifest), "--extraction", str(priv / "extract_v1.jsonl"),
                          "--private-rows-out", str(priv / "score_v1_rows.jsonl"),
                          "--summary-out", str(out / "score_v1_summary.json"), "--markdown-out", str(out / "SCORE_V1_RAW.md")]))
