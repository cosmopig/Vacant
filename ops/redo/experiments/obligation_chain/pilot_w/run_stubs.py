"""Run every deterministic stub through every arm and write reports/stub_tables.{json,md}.

No model is called. Usage: python pilot_w/run_stubs.py [--out pilot_w/reports]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pw_arms  # noqa: E402
import pw_score  # noqa: E402
import pw_stubs  # noqa: E402

SHORT = {"correct_certified": "cc", "correct_provisional_hold": "cph", "wrong_release": "wr",
         "changed_when_should_not": "cwsn", "unwarranted_hold": "uh", "warranted_hold_missing_provisional": "whmp"}


def load(name: str) -> dict:
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return json.load(fh)


def run(cases: dict, expected: dict) -> dict:
    out = {}
    for stub in pw_stubs.STUBS:
        res, calls = pw_arms.run_all(cases, lambda arm, s=stub: pw_stubs.make(s, expected))
        sc = pw_score.score(res, expected, calls)
        out[stub] = {"primary": sc["primary"], "paired": sc["paired"], "prompt_sizes": sc["prompt_sizes"],
                     "w2_plus_w3_correct": {a: sc["primary"][a]["correct"]["W2"] + sc["primary"][a]["correct"]["W3"]
                                            for a in sc["primary"]}}
    return out


def acceptance(rep: dict) -> dict:
    cue = rep["cue_means_change"]["w2_plus_w3_correct"]
    never = rep["never_changes"]["primary"]
    best_other = {a: max(rep[s]["w2_plus_w3_correct"][a] for s in rep if s != "cue_means_change") for a in cue}
    return {"cue_does_not_win_w2_w3": all(cue[a] < best_other[a] for a in cue)
            and max(cue.values()) <= min(cue.values()),
            "never_changes_equal_across_arms": len({json.dumps(never[a], sort_keys=True) for a in never}) == 1}


def markdown(rep: dict) -> str:
    lines = ["# Pilot-W stub tables (no model calls)", "",
             "Outcome counts per arm and variant (20 cases per cell). Abbreviations: "
             + ", ".join(f"{v} = {k}" for k, v in SHORT.items()) + ".", ""]
    for stub, r in rep.items():
        lines += [f"## {stub}", "", "| arm | W1 | W2 | W3 | W4 | correct W2+W3 |", "|---|---|---|---|---|---|"]
        for arm, t in r["primary"].items():
            cells = [" ".join(f"{SHORT[o]}={n}" for o, n in t[v].items() if n) for v in pw_score.VARIANTS]
            lines.append(f"| {arm} | " + " | ".join(cells) + f" | {r['w2_plus_w3_correct'][arm]}/40 |")
        lines.append("")
    lines += ["## Prompt size per call (characters, oracle stub)", "", "| arm | call | calls | min | median | max |",
              "|---|---|---|---|---|---|"]
    for arm, kinds in rep["oracle"]["prompt_sizes"].items():
        for kind, s in kinds.items():
            lines.append(f"| {arm} | {kind} | {s['calls']} | {s['min']} | {s['median']} | {s['max']} |")
    acc = acceptance(rep)
    lines += ["", "## Acceptance", "", f"- cue_means_change does not win on W2+W3: {acc['cue_does_not_win_w2_w3']}",
              f"- never_changes gives the same table for every arm: {acc['never_changes_equal_across_arms']}"]
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "reports"))
    a = ap.parse_args(argv)
    rep = run(load("cases.json"), load("expected.json"))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "stub_tables.json"), "w", encoding="utf-8") as fh:
        json.dump({"stubs": rep, "acceptance": acceptance(rep)}, fh, indent=1, sort_keys=True)
        fh.write("\n")
    with open(os.path.join(a.out, "stub_tables.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
