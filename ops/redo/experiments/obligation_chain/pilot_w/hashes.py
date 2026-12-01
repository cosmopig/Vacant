"""Write / check pilot_w/SHA256SUMS (generated case files, prompts, policy, labelled pointers,
ability-gate questions and prompt, the scripts that talk to a real endpoint, and the shallow-rule
check with its report).

Usage: python pilot_w/hashes.py [--check]
"""
from __future__ import annotations

import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ("cases.json", "expected.json", "policy_w.yaml", "prompts/handoff.txt", "prompts/return.txt",
         "checker_validation/labelled_pointers.json", "gate_ability/cases.json", "gate_ability/expected.json",
         "gate_ability/prompt.txt", "gate_ability/run_gate.py", "pw_run_model.py", "probe_params.py",
         "measure_max_gen.py", "shallow.py", "reports/shallow_rules.json", "reports/shallow_rules.md")


def sums() -> str:
    out = []
    for f in FILES:
        with open(os.path.join(HERE, f), "rb") as fh:
            out.append(f"{hashlib.sha256(fh.read()).hexdigest()}  {f}")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    path = os.path.join(HERE, "SHA256SUMS")
    if "--check" in argv:
        with open(path, encoding="utf-8") as fh:
            ok = fh.read() == sums()
        print("OK" if ok else "MISMATCH")
        return 0 if ok else 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(sums())
    print(sums(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
