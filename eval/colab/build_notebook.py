"""Writes vacant_eval.ipynb (one 'Run all' on Colab). Re-run after changing a cell."""
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
SHA = (HERE / "SUITE_SHA256").read_text().strip()

md0 = f"""# VACANT eval on Colab — open model + pi + Vacant, frozen 20-task suite

**Runtime → Change runtime type → T4 GPU**, then **Runtime → Run all**. Takes about 45–70 min on a T4.
Everything runs inside this notebook (no tunnel, no account, no API key). Only open-source parts:
Ollama + Qwen2.5-14B-Instruct (Q4_K_M), pi coding agent 1.7.0, Vacant from branch `product/usability-pass-4`.

**What to copy back:** the whole output of the **last cell**, from `VACANT_RESULTS_BEGIN` to `VACANT_RESULTS_END`.
If the session dies midway, re-run all: finished runs are kept only within the same runtime, and every finished run
was also printed as a `RUN_RESULT` line in the run cell, so copy those too.

Suite sha256 (frozen before any result): `{SHA}`"""

c_params = f'''# ── parameters ──
BRANCH = "product/usability-pass-4"
MODEL_TAG = "qwen2.5:14b-instruct-q4_K_M"   # pinned; ~9 GB
MIN_VRAM_GIB = 14            # below this the run stops instead of silently using a smaller model
ALLOW_SMALLER = False        # set True (and MODEL_TAG = "qwen2.5:7b-instruct-q4_K_M") on a smaller GPU
REPS = 1                     # 20 runs per rep (~25–45 min on a T4 with 14B)
TIME_BUDGET_MIN = 50         # no new run starts after this many minutes in the run cell
TIMEOUT_S = 300              # per run
TEMPERATURE = 0.3            # seeds 1000+rep, set through pi's models.json samplingParams
CTX = 16384
SUITE_SHA256 = "{SHA}"
import os, subprocess, json, time, pathlib, sys, shutil, urllib.request
W = pathlib.Path("/content/vacant_eval"); W.mkdir(parents=True, exist_ok=True)
def sh(cmd, check=True, **kw):
    print("$", cmd if isinstance(cmd, str) else " ".join(cmd), flush=True)
    if isinstance(cmd, str):
        cmd_run = ["/bin/bash", "-o", "pipefail", "-c", cmd]
    else:
        cmd_run = cmd
    r = subprocess.run(cmd_run, text=True, capture_output=True, stdin=subprocess.DEVNULL, **kw)
    out = (r.stdout or "") + (r.stderr or "")
    print(out[-3000:], flush=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"failed ({{r.returncode}}): {{cmd}}")
    return out
PROV = {{"branch": BRANCH, "model_tag": MODEL_TAG, "temperature": TEMPERATURE, "ctx": CTX, "reps": REPS,
        "suite_sha256": SUITE_SHA256, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}'''

c_gpu = '''# ── GPU ──
out = sh("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits", check=False)
try:
    name, mib = [x.strip() for x in out.strip().splitlines()[-1].split(",")]
    vram = int(mib) / 1024
except Exception:
    name, vram = "none", 0.0
PROV.update(gpu=name, vram_gib=round(vram, 1))
print(f"GPU: {name}, {vram:.1f} GiB")
if vram < MIN_VRAM_GIB and not ALLOW_SMALLER:
    raise SystemExit(f"STOP: {vram:.1f} GiB VRAM < {MIN_VRAM_GIB}. Pick a T4 (Runtime → Change runtime type), "
                     "or set ALLOW_SMALLER=True and MODEL_TAG to a 7B tag.")'''

c_ollama = '''# ── Ollama (open source, MIT) serving the model on the GPU ──
sh("apt-get -qq update > /dev/null; apt-get -qq install -y zstd pciutils lshw > /dev/null", check=False)
assert shutil.which("zstd"), "STOP: zstd could not be installed (the Ollama installer needs it)"
if not shutil.which("ollama"):
    sh("curl -fsSL https://ollama.com/install.sh | sh")
env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NUM_PARALLEL="1", OLLAMA_FLASH_ATTENTION="1",
           OLLAMA_KV_CACHE_TYPE="q8_0", OLLAMA_CONTEXT_LENGTH=str(CTX), OLLAMA_KEEP_ALIVE="-1",
           OLLAMA_MAX_LOADED_MODELS="1")
if subprocess.run("curl -s 127.0.0.1:11434/api/version", shell=True, capture_output=True).returncode != 0:
    subprocess.Popen(["ollama", "serve"], env=env, stdout=open(W / "ollama.log", "w"), stderr=subprocess.STDOUT)
for _ in range(90):
    if subprocess.run("curl -s 127.0.0.1:11434/api/version", shell=True, capture_output=True).returncode == 0:
        break
    time.sleep(1)
else:
    print((W / "ollama.log").read_text()[-3000:])
    raise SystemExit("STOP: the Ollama server did not come up (log above)")
PROV["ollama_version"] = sh("ollama --version", check=False).strip().splitlines()[-1]
t0 = time.time(); sh(f"ollama pull {MODEL_TAG} 2>&1 | tail -2"); print(f"pull: {time.time()-t0:.0f}s")
(W / "Modelfile").write_text(f"FROM {MODEL_TAG}\\nPARAMETER num_ctx {CTX}\\n")
sh(f"ollama create vacant-model -f {W/'Modelfile'}")
PROV["model_digest"] = sh(f"ollama show {MODEL_TAG} --modelfile | grep -m1 '^FROM' ", check=False).strip()[-80:]
# tool-call smoke test through the OpenAI-compatible endpoint (what pi uses)
req = {"model": "vacant-model", "messages": [{"role": "user", "content": "Read the file data.csv."}],
       "tools": [{"type": "function", "function": {"name": "read", "description": "Read a file",
                  "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}],
       "temperature": 0}
r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/v1/chat/completions",
        data=json.dumps(req).encode(), headers={"Content-Type": "application/json"}), timeout=600)
msg = json.loads(r.read())["choices"][0]["message"]
print("tool_calls:", msg.get("tool_calls"))
assert msg.get("tool_calls"), "STOP: the model did not return a tool call through /v1/chat/completions"
ps = sh("ollama ps", check=False); PROV["ollama_ps"] = ps.strip().splitlines()[-1][:160]
if "100% GPU" not in ps:
    print("WARNING: the model is not fully on the GPU (see ollama ps); runs will be slow")'''

c_pi = '''# ── Node 22 + pi coding agent 1.7.0 (open source) ──
NODE = "v22.21.1"   # pi 1.7.0 needs node >= 22.19
if not pathlib.Path(f"/content/node-{NODE}-linux-x64/bin/node").exists():
    sh(f"cd /content && curl -fsSLO https://nodejs.org/dist/{NODE}/node-{NODE}-linux-x64.tar.xz && tar xf node-{NODE}-linux-x64.tar.xz")
os.environ["PATH"] = f"/content/node-{NODE}-linux-x64/bin:/content/npm-pi/bin:" + os.environ["PATH"]
sh("npm install -g --prefix /content/npm-pi @earendil-works/pi-coding-agent@1.7.0 --loglevel=error")
PROV["pi_version"] = sh("pi --version").strip().splitlines()[-1]'''

c_vacant = '''# ── Vacant from the branch (sparse clone: only the package + eval files) ──
import hashlib
if not pathlib.Path("/content/Vacant/.git").exists():
    sh(f"cd /content && git clone -q --depth 1 --filter=blob:none --sparse -b {BRANCH} https://github.com/cosmopig/Vacant.git")
    sh("cd /content/Vacant && git sparse-checkout set vacant_network eval")
PROV["vacant_commit"] = sh("cd /content/Vacant && git rev-parse HEAD").strip().splitlines()[-1]
got = hashlib.sha256(open("/content/Vacant/eval/colab/suite_ext.py", "rb").read()).hexdigest()
print("suite sha256:", got)
assert got == SUITE_SHA256, "STOP: the task suite differs from the frozen one"
sh("pip -q install uv")
if not pathlib.Path("/content/vvenv/bin/python").exists():
    sh("uv venv -q /content/vvenv --python 3.11 || uv venv -q --clear /content/vvenv")
sh("uv pip install -q --python /content/vvenv/bin/python /content/Vacant")
VPY = "/content/vvenv/bin/python"
PROV["vacant_version"] = sh(f"{VPY} -c 'import vacant_network as v; print(v.__version__)'").strip().splitlines()[-1]
# a fresh HOME for the agent, with Vacant installed the way a user would
PIHOME = pathlib.Path("/content/pihome"); PIHOME.mkdir(exist_ok=True)
venv_env = dict(os.environ, HOME=str(PIHOME), PATH="/content/vvenv/bin:" + os.environ["PATH"], LANG="en_US.UTF-8")
venv_env.pop("LC_ALL", None)
inst = subprocess.run(["/content/vvenv/bin/vacant", "install", "--agents", "pi"], env=venv_env, text=True,
                      capture_output=True, stdin=subprocess.DEVNULL)
print(inst.stdout[-800:], inst.stderr[-800:])
assert inst.returncode == 0, "STOP: vacant install failed (see above)"
ext = list((PIHOME / ".pi/agent/extensions").glob("*"))
print("pi extension:", ext); assert ext, "STOP: vacant install did not add the pi extension"'''

c_smoke = '''# ── pre-flight: one trivial task end to end (agent starts, tools work, Vacant records) ──
RUN = ["python3", "/content/Vacant/eval/colab/run_eval.py", "--pi-home", str(PIHOME), "--vacant-python", VPY,
       "--provider", "colab", "--model", "vacant-model", "--ctx", str(CTX), "--temperature", str(TEMPERATURE),
       "--timeout", str(TIMEOUT_S)]
shutil.rmtree(W / "preflight", ignore_errors=True)
p = subprocess.run(RUN + ["--out", str(W / "preflight"), "--tasks", "T6_negative_control", "--rep-start", "0"],
                   text=True, capture_output=True, stdin=subprocess.DEVNULL,
                   env=dict(os.environ, PATH="/content/vvenv/bin:" + os.environ["PATH"]))
print(p.stdout[-1500:], p.stderr[-1500:])
pf = W / "preflight/results.jsonl"
assert pf.exists(), "STOP: pre-flight: the agent did not start (see the output above: pi or the model endpoint)"
row = json.loads(pf.read_text().splitlines()[-1])
PROV["preflight"] = {k: row.get(k) for k in ("outcome", "rc", "secs", "trace", "steps")}
assert row.get("trace") == "ok" and row.get("steps", 0) > 0, "STOP: pre-flight failed (see above)"
print("PRE-FLIGHT OK:", PROV["preflight"])'''

c_run = '''# ── the suite (prints one RUN_RESULT line per finished run) ──
t0 = time.time()
proc = subprocess.Popen(RUN + ["--out", str(W / "suite"), "--reps", str(REPS), "--budget-min", str(TIME_BUDGET_MIN)],
                        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                        env=dict(os.environ, PATH="/content/vvenv/bin:" + os.environ["PATH"]))
for line in proc.stdout:
    print(line.rstrip(), flush=True)
    if line.startswith(("RUN_BUDGET_REACHED", "RUN_FATAL")):
        PROV["stopped_early"] = line.strip()[:400]
proc.wait()
PROV["suite_minutes"] = round((time.time() - t0) / 60, 1); PROV["suite_rc"] = proc.returncode
print("suite finished, rc", proc.returncode, "minutes", PROV["suite_minutes"])'''

c_out = '''# ── results: copy everything from VACANT_RESULTS_BEGIN to VACANT_RESULTS_END ──
sys.path.insert(0, "/content/Vacant/eval/colab")
import run_eval
rows = []
if (W / "suite/results.jsonl").exists():
    for x in (W / "suite/results.jsonl").read_text().splitlines():
        try:
            rows.append(json.loads(x))
        except ValueError:
            pass
rows = list({r.get("id"): r for r in rows}.values())
print("VACANT_RESULTS_BEGIN")
print("PROVENANCE " + json.dumps(PROV))
if rows:
    print("SUMMARY " + json.dumps(run_eval.summary(str(W / "suite"))))
for r in rows:
    print("ROW " + json.dumps({k: r.get(k) for k in ("id", "cat", "outcome", "sent_kinds", "rounds", "pre_oracle",
          "final_oracle", "engaged_steps", "check_cleared", "final_left_open", "final_findings", "rc", "secs",
          "truncated", "error_stop", "trace", "steps")}))
for r in rows:
    if r.get("sent_back") or not r.get("final_oracle"):
        print("DETAIL " + json.dumps({"id": r["id"], "sent": r.get("sent_brief"), "vacant": r.get("vacant_line"),
              "final": (r.get("final_text_tail") or "")[-160:], "error": r.get("error")}))
print("VACANT_RESULTS_END")
sh(f"cd /content && zip -qr vacant_eval_results.zip vacant_eval -x '*/pre/*'", check=False)
try:
    from google.colab import files; files.download("/content/vacant_eval_results.zip")
except Exception as e:
    print("download skipped:", e)'''

cells = [("markdown", md0), ("code", c_params), ("code", c_gpu), ("code", c_ollama), ("code", c_pi),
         ("code", c_vacant), ("code", c_smoke), ("code", c_run), ("code", c_out)]
nb = {"nbformat": 4, "nbformat_minor": 5,
      "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                   "kernelspec": {"name": "python3", "display_name": "Python 3"},
                   "language_info": {"name": "python"}},
      "cells": [{"cell_type": t, "metadata": {}, "source": src.splitlines(keepends=True),
                 **({"execution_count": None, "outputs": []} if t == "code" else {})}
                for t, src in cells]}
for c in nb["cells"]:
    c["id"] = f"c{nb['cells'].index(c)}"
(HERE / "vacant_eval.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")
print("wrote", HERE / "vacant_eval.ipynb")
