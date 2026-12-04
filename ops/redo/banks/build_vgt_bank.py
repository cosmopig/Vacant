#!/usr/bin/env python3
"""confirm5 (2026-12-04): convert an existing V/GT code bank (ops/vacantrun/colab_banks_20260927/<bank>: templates/ + hidden/) into the
redo.py staged-scorer layout, WITHOUT changing any test case:

  <out>/<task>/workspace/   goal.md, contract.md, run_tests.sh   (byte copies of the template)
                            tests_visible/test_visible.py         (template file + an appended unittest wrapper
                                                                   so that vacant 0.9.2's python_unittest path
                                                                   runs the same check_* functions)
  <out>/<task>/hidden/test_hidden.py                              (byte copy of the bank's hidden file)
  <out>/<task>/scorer.py                                          (runs every check_* in hidden/test_hidden.py
                                                                   against <final_ws>/solution.py; prints JSON)
  <out>/MANIFEST.json                                             (sha256 of every written file + source sha)

  python3 build_redo_bank.py --src <bank dir> --out <out dir> --tasks id1,id2,...
"""
import argparse, hashlib, json, os, pathlib, shutil

PROMPT = ("Read goal.md and contract.md in this directory and do what they say. "
          "Use your tools to write the file.")

WRAP = '''

# --- unittest wrapper (added by build_redo_bank.py; runs the same check_* functions above) ---
import unittest as _ut


class VisibleChecks(_ut.TestCase):
    pass


for _n, _f in sorted(dict(globals()).items()):
    if _n.startswith("check_") and callable(_f):
        setattr(VisibleChecks, "test_" + _n, (lambda f: (lambda self: f()))(_f))
'''

SCORER = r'''import importlib.util, json, os, sys, traceback, signal
hidden, ws = sys.argv[1], sys.argv[2]
sys.path.insert(0, ws)
os.chdir(ws)
limit = float(os.environ.get("SUITE_TIMEOUT_S", "60"))
def _alarm(*a): raise TimeoutError("suite timeout")
signal.signal(signal.SIGALRM, _alarm); signal.setitimer(signal.ITIMER_REAL, limit)
passed = total = 0; status = "ok"
try:
    spec = importlib.util.spec_from_file_location("hidden_checks", os.path.join(hidden, "test_hidden.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    checks = [getattr(mod, n) for n in sorted(dir(mod)) if n.startswith("check_") and callable(getattr(mod, n))]
    total = len(checks)
    for c in checks:
        try:
            c(); passed += 1
        except TimeoutError:
            raise
        except Exception:
            pass
except TimeoutError:
    status = "timeout"
except Exception:
    status = "load_error"
print(json.dumps({"pass": status == "ok" and total > 0 and passed == total, "tests_passed": passed, "tests_total": total, "status": status}))
'''


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, action="append", help="bank dir; may repeat"); ap.add_argument("--out", required=True); ap.add_argument("--tasks", required=True)
    a = ap.parse_args()
    srcs, out = [pathlib.Path(s) for s in a.src], pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    man = {"schema": "vacant.redo.vgt_bank/1", "sources": {s.name: sha(s / "bank_manifest.json") for s in srcs},
           "builder_sha256": sha(__file__), "tasks": {}}
    for t in [x for x in a.tasks.split(",") if x]:
        src = next(s for s in srcs if (s / "templates" / t).is_dir())
        tpl, hid = src / "templates" / t, src / "hidden" / t
        d = out / t
        (d / "workspace" / "tests_visible").mkdir(parents=True); (d / "hidden").mkdir()
        for f in ("goal.md", "contract.md", "run_tests.sh"):
            shutil.copy2(tpl / f, d / "workspace" / f)
        vis = (tpl / "tests_visible" / "test_visible.py").read_text(encoding="utf-8")
        head = "import os as _os, sys as _sys\n_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # added by build_redo_bank.py: workspace root on path\n"
        (d / "workspace" / "tests_visible" / "test_visible.py").write_text(head + vis + WRAP, encoding="utf-8")
        shutil.copy2(hid / "test_hidden.py", d / "hidden" / "test_hidden.py")
        (d / "scorer.py").write_text(SCORER, encoding="utf-8")
        (d / "instruction.txt").write_text(PROMPT + "\n", encoding="utf-8")  # same prompt text as confirm4 (redo.py DEFAULT_PROMPT)
        man["tasks"][t] = {"source": src.name, "files": {str(p.relative_to(d)): sha(p) for p in sorted(d.rglob("*")) if p.is_file()}}
    (out / "MANIFEST.json").write_text(json.dumps(man, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(json.dumps({"out": str(out), "tasks": len(man["tasks"])}))


if __name__ == "__main__":
    main()
