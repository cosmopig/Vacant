# C 第二步事前評估：ExpT 能不能照現狀搬上 Colab VM（只評估，不改程式）

日期：2026-11-29。範圍只有 `ops/d2/run_expT.py`、它用的 bwrap＋netns 沙箱、靜態來源站、vLLM OpenAI 端點與私有教材上傳。**本檔不授權發射，也不表示已實測 Colab VM**；凡標「未知」者都必須在 VM 冒煙時以讀回結果落盤。

## 總結

`run_expT.py` 的靜態站與 egress 架構本身不依賴 LM Studio，理論上可以改用 Colab VM 本機 vLLM OpenAI endpoint；但**不能照現狀直接說 bwrap＋netns 在 Colab 可跑**。至少有三個硬缺口：

1. Colab 的 `vm_setup.sh` 目前只裝 Node、pi、vLLM 與 Python 套件，**沒有裝 bubblewrap**；Colab VM 是否有 `bwrap`、kernel 是否允許所需 namespace，repo 內沒有證據，必須先探測（出處：`ops/redo/colab/vm_setup.sh:234-292`；`vacant_network/vrun/sandbox.py:586-599` 顯示可用性只能 runtime probe）。
2. `ops/d2/bwrap_expT_agent.sh` 假設本機 pi／node 安裝在使用者家目錄的固定布局；Colab 的 `vm_setup.sh` 安裝在 `/opt/redo` 並只 symlink 到 `/usr/local`，兩者不一致（出處：`ops/d2/bwrap_expT_agent.sh:20-27`；`ops/redo/colab/vm_setup.sh:238-262`）。
3. netns 模式把 agent 的所有 HTTP 流量導入 egress/proxy 通道；這與 `vacant_network/trace/egress.py` 文件寫的「模型請求要排除在代理之外」有設計張力。即使這是為了網路隔離而刻意為之，也必須用**真 pi**在完全相同的 bwrap_netns 裡證明模型呼叫真的走通且只走推論路徑；只用 curl/python 自測不等於 pi 會遵守 proxy 環境（出處：`vacant_network/trace/egress.py:6-10`；`ops/d2/run_expT.py:619-650`；`ops/d2/netns_selftest.py:1-8`）。

## 需要改什麼／驗什麼（逐條）

### A. bubblewrap 與 user namespace

1. **安裝或提供 `bwrap`。** 現有 Colab setup 只安裝 Node、pi、opencode（可選）與 vLLM；沒有 `apt install bubblewrap` 或等價步驟。需要在 VM setup 或 ExpT 專用 setup 加安裝／固化 bubblewrap，並記版本與 sha（出處：`ops/redo/colab/vm_setup.sh:234-292`）。
2. **VM 上先做 namespace 能力探測，不得假定 Colab 容器允許。** `bwrap_expT_agent.sh` 會 unshare pid/ipc/uts，netns 時再 `--unshare-net`；`vacant_network/vrun/sandbox.py` 的經驗是不同主機 AppArmor／userns 政策不同，所以它的 `available()` 是實際跑 `bwrap ... true` 而不是看文件。ExpT 在 Colab 也必須做同級 probe，失敗即 infra stop（出處：`ops/d2/bwrap_expT_agent.sh:21-34`；`vacant_network/vrun/sandbox.py:540-599`）。
3. **要跑完整 `ops/d2/netns_selftest.py`，不是只跑 `bwrap true`。** 該測試明確要求同一套來源伺服器、egress proxy、unix-socket 轉送與 bwrap wrapper，並逐項檢查封鎖與放行；這是目前 repo 內最接近正式形狀的量具（出處：`ops/d2/netns_selftest.py:1-8`、`:133-178`）。

### B. bwrap wrapper 的檔案系統布局

4. **修正或适配 pi/node 路徑。** wrapper 用 `$HOME/.local/bin/node` 推 node root、bind `$HOME/.piinstall` 並造 `$HOME/.local/bin/pi` symlink；Colab setup 實際把 node 放在 `/opt/redo/node`、pi 放在 `/opt/redo/pi`，再 symlink 到 `/usr/local`。在 bwrap 的最小 rootfs 裡，`/opt/redo/node`、`/opt/redo/pi` 不會自動存在，且 `$HOME/.local/bin/node` 也不存在。要麼改 wrapper 參數化，要麼在 VM 上建立它預期的唯讀布局；不能用本機路徑硬抄（出處：`ops/d2/bwrap_expT_agent.sh:20-27`；`ops/redo/colab/vm_setup.sh:238-262`）。
5. **確認 `/usr/local` 內容在 sandbox 中可執行。** wrapper bind `/usr` 與 `/etc`，Colab setup 把 `/usr/local/bin/node`、`/usr/local/bin/pi` 指到 `/opt/redo`；若只 bind `/usr` 而不 bind `/opt/redo`，symlink 會成為死鏈。這是第 4 條的一部分，但要單獨用 `bwrap ... pi --version` 驗（出處同上）。
6. **venv 必須以真實路徑 bind。** `run_expT.py` 由 `vacant_python` 推 venv dir 並傳給 wrapper；wrapper 再 `--ro-bind` 該目錄。Colab plan 目前預期 `/opt/redo/d2v52_venv`；發射前要確認該目錄不是依賴未 bind 的 symlink 外層（出處：`ops/d2/run_expT.py:548-552`；`ops/d2/bwrap_expT_agent.sh:25`；`ops/d2/plans/expT_colab_e4b.json:76`）。

### C. netns、egress proxy 與模型端點

7. **netns 內沒有 host loopback；模型呼叫必須被證明會走 proxy。** `run_expT.py` 在 `agent_sandbox == "bwrap_netns"` 時把 proxy 變數全設到沙箱 loopback 的轉送埠並清掉 `NO_PROXY`；外側 `sockfwd.py` 再把 unix socket 接到 egress proxy，並只放行本格 source host 與從 `models.json` 讀到的模型 endpoint（出處：`ops/d2/run_expT.py:619-650`）。這意味著：若 pi 不使用 proxy 環境，模型呼叫在 netns 裡沒有第二條路；必須用真 pi 冒煙，不得只用 generic HTTP client 代替。
8. **白名單解析要跟 rendered `models.json` 實際格式一致。** runner 用 regex 掃 `live/cfg/models.json` 裡的 URL 字串，取 host 與 port 加入 model endpoint 白名單；vLLM endpoint 是 loopback HTTP。若 render 後 URL 不是這個簡單形狀（例如沒有 port、IPv6、或不是 http），白名單會漏。需要把 rendered `models.json` 的 sha 與實際 `baseUrl` 欄位記入發射補充（出處：`ops/d2/run_expT.py:625-636`；`ops/redo/colab/render_models.py` 與 `ops/redo/colab/models.json.tmpl`）。
9. **egress proxy 會記錄經代理的 response body；模型流量是否可進代理要明示裁決。** `egress.py` 的誠實邊界寫模型請求應排除在代理外；但 netns 為了封網清掉 `NO_PROXY`，`sockfwd.py` 又只准模型 inference paths。這不是一定不能做，而是設計上從「模型流量不經 Vacant」變成「模型流量經過受控代理，且只准 `/v1/chat/completions`、`/v1/completions`、`/v1/models`」。若維持這設計，預註冊與發射補充必須明寫，並確認記錄不會把模型 response 當教材來源混入 `source_fetch`（出處：`vacant_network/trace/egress.py:6-10`、`:53-82`；`ops/d2/sockfwd.py:7-18`）。
10. **`sockfwd.py` 的模型路徑白名單與 vLLM OpenAI endpoint 相容，但不含 `/v1/responses`。** 這對 pi 的 chat/completions 用法是優點；若 provider 或 pi 版本改用 Responses API 就會被 403。冒煙要讀實際 request path 與 `net_blocked.jsonl`（出處：`ops/d2/sockfwd.py:10-17`、`:68-70`）。

### D. 靜態站與教材

11. **靜態站本身可在 Colab 跑。** `run_expT.py` 用 stdlib `ThreadingHTTPServer` 在 loopback 開 `source_server.py`，只讀 routes 對應的 frozen cycle-0 靜態檔；不傳 `--dynamic`，並逐檔 pinning sha256（出處：`ops/d2/run_expT.py:2287-2319`；`ops/d2/source_server.py:1-10`、`:58-90`、`:101-106`；`ops/d2/run_expT.py:721-734`）。需要的是 Python 3 標準庫，不需要額外網路服務。
12. **port 固定值要改成空值或確認無衝突。** plan 目前固定 server port 18262；runner 已能 port=0 自動挑空埠，但現 plan 寫死固定值。多台或殘留行程同 VM 時會拒跑；若要無人值守，建議改由 runner 自動挑埠，或把固定 port 的占用檢查列為 preflight（出處：`ops/d2/plans/expT_colab_e4b.json:25-27`；`ops/d2/run_expT.py:2287-2319`）。
13. **教材目錄必須上傳到 VM 且以 `D2_PRIVATE` 指到，不進 git。** `load_materials_specs` 只接受 plan 的 `materials[].dir`，逐個讀 `manifest.json` 並核 sha256；manifest 不符就拒跑。現有 Colab plan 已在 `colab_requirements.materials_upload` 寫明要把兩個教材 tarball 上傳到 VM 的 `/srv/d2/materials` 並 export `D2_PRIVATE`；這些教材與任何本機私有路徑不得進 git（出處：`ops/d2/run_expT.py:139-190`；`ops/d2/plans/expT_colab_e4b.json:83-107`）。
14. **oracle truth 只在 TO 需要時載入。** `include_oracle_truth` 只有 arms 含 TO 才為真；若後續裁決降臂去掉 TO，教材 truth 暴露面會少一層，但目前的 7-arm plan 需要它。搬運與權限要按私有教材處理（出處：`ops/d2/run_expT.py:299-302`、`:187-189`）。

### E. LM Studio provider 改 vLLM OpenAI endpoint

15. **plan 的 provider/model/health 欄位已有 vLLM 形狀，不必重寫 runner。** `run_expT.py` 只是把这些字串传給 pi `--provider/--model`，健康檢查直接打 `health_url` 並找 `health_contains`；現有 `expT_colab_e4b.json` 已是 `colab-vllm-nothink`＋`gemma-4-e4b-it-qat`＋vLLM health（出處：`ops/d2/run_expT.py:192-229`、`:541-547`、`:2321-2333`；`ops/d2/plans/expT_colab_e4b.json:56-75`）。
16. **真正要動的是 VM 上的 pi `models.json` 與安装布局。** `run_expT.py` 每格從 `agentcfg.dir` 複製 `models.json`/`extensions` 到 live/cfg；因此 VM 上先用 Colab `vm_setup.sh`/`render_models.py` 產生正確 vLLM endpoint，再讓 `agentcfg.dir` 指到那份 config。不能用 LM Studio 時代的 models.json（出處：`ops/d2/run_expT.py:744-755`；`ops/redo/colab/vm_setup.sh:217-219`）。
17. **既存 plan 說 “No bwrap on Colab VM”，與本次目標直接衝突。** `ops/d2/plans/expT_colab_e4b.json` 的 prereg model 字串目前寫死「No bwrap on Colab VM」，且沒有 `agent_sandbox` 欄位；若要 bwrap_netns，必須另起修訂版 plan/prereg，不是默默加沙子（出處：`ops/d2/plans/expT_colab_e4b.json:112-116`；`ops/d2/run_expT.py:548-554`）。
18. **Anthropic escalation 與小模型沙箱要分開處理。** runner 明確不把 `ANTHROPIC_API_KEY` 傳入小模型 agent env；host-side TE/TER 仍需要外連 Anthropic。若 Colab 預算或網路政策不允許外連，TE/TER 不能跑；這與 vLLM 小模型 endpoint 無關，但在搬遷清單裡不可漏（出處：`ops/d2/run_expT.py:403-447`；`ops/d2/plans/expT_colab_e4b.json:13-21`）。

### F. 最小冒煙閘門（建議寫入後續發射補充）

19. 在 Colab VM 上依序記錄：`bwrap` 版本與 `bwrap ... true` 結果、netns selftest 全量輸出、真 pi 在 bwrap_netns 內一次最小 chat completion 是否成功、source_server 對 frozen page 的 access log、egress/source_fetch 是否只包含教材頁。任一項失敗即 infra stop，不降級成無沙箱正式批（依據：`ops/d2/netns_selftest.py:1-8`；`ops/d2/run_expT.py:619-650`；`vacant_network/vrun/sandbox.py:586-599`）。
20. 若決策方接受「無 bwrap」版本，那是另一個設計：現有 plan 文字确实是那样寫，但它不能聲稱有確認批次要求的隔離；兩種版本的結果不得混稱（出處：`ops/d2/plans/expT_colab_e4b.json:112-116`；`ops/d2/plans/expTc_drafts_qwen9b.json:173-176`）。
