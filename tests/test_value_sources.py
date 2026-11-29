"""Where a written value may come from (2026-11-29, real OpenCode 1.19.6 TUI + Qwen2.5-3B run):
- a grep over the project listed the agent's own notes.md line "Sum of qty: 12345", which made the
  wrong 12345 in answer.txt look sourced and let it through on the last round;
- the right answer 12 (3+5+4) was sent back as unsourced, because the opened CSV was only checked as
  part of the joined corpus and OpenCode's read output carries `1: ` line numbers."""
from __future__ import annotations

from tests.test_outside_writes import _hook, proj  # noqa: F401  (fixture)

PROMPT = "Sum the qty column of data.csv, write just the number to answer.txt, and describe data.csv in notes.md."
READ_OUT = ("<path>data.csv</path>\n<type>file</type>\n<content>\n1: name,qty\n2: apple,3\n3: pear,5\n"
            "4: fig,4\n\n(End of file - total 4 lines)\n</content>")


def _setup(proj, out):
    (proj / "data.csv").write_text("name,qty\napple,3\npear,5\nfig,4\n")
    _hook(proj, "prompt", prompt=PROMPT)
    _hook(proj, "pre_tool", tool="read", input={"filePath": "data.csv"}, call_id="r1")
    _hook(proj, "post_tool", tool="read", input={"filePath": "data.csv"}, call_id="r1", output=READ_OUT)
    for i, (name, text) in enumerate((("notes.md", f"Sum of qty: {out}\n"), ("answer.txt", f"{out}\n"))):
        w = {"filePath": name, "content": text}
        _hook(proj, "pre_tool", tool="write", input=w, call_id=f"w{i}")
        (proj / name).write_text(text)
        _hook(proj, "post_tool", tool="write", input=w, call_id=f"w{i}", output="Wrote file successfully.")


def test_a_column_sum_from_an_opened_csv_counts_as_sourced(proj):
    _setup(proj, 12)
    assert _hook(proj, "stop", final_text="Sum of qty: 12.")["action"] == "allow"


def test_numbered_read_output_alone_is_a_table(proj):
    # the CSV is not named in the request, so only the read tool's numbered output can source 12
    (proj / "data.csv").write_text("name,qty\napple,3\npear,5\nfig,4\n")
    _hook(proj, "prompt", prompt="Sum the qty column of the csv here and write just the number to answer.txt.")
    for i, out in enumerate(("     1→name,qty\n     2→apple,3\n     3→pear,5\n     4→fig,4\n",)):
        _hook(proj, "pre_tool", tool="read", input={"file_path": "data.csv"}, call_id=f"r{i}")
        _hook(proj, "post_tool", tool="read", input={"file_path": "data.csv"}, call_id=f"r{i}", output=out)
    w = {"file_path": "answer.txt", "content": "12\n"}
    _hook(proj, "pre_tool", tool="write", input=w, call_id="w")
    (proj / "answer.txt").write_text("12\n")
    _hook(proj, "post_tool", tool="write", input=w, call_id="w", output="ok")
    assert _hook(proj, "stop", final_text="12.")["action"] == "allow"


def test_numbered_runs_and_hit_filter_formats():
    from vacant_network.trace.evidence import _drop_deliverable_hits as drop, _numbered_runs
    assert _numbered_runs("<content>\n1: a,b\n2:\n3: 1,2\n</content>\n00001| x,y\n00002| 3,4") == \
        ["a,b\n\n1,2", "x,y\n3,4"]
    d = {"notes.md"}
    out = ("data.csv:1:qty\nnotes.md:Sum: 12345\nnotes.md-2-ctx 12345\n./notes.md:3:x\n"
           "/w/p/notes.md:4:y\ndata/notes.md:5:keep 7\n\x1b[35mnotes.md\x1b[0m:6:z\n"
           "notes.md\n1:heading 12345\n\nother.txt:9:keep 8")
    assert drop(out, d, "/w/p") == "data.csv:1:qty\ndata/notes.md:5:keep 7\nother.txt:9:keep 8"


def test_grep_hits_in_the_agents_own_files_are_not_a_source(proj):
    _setup(proj, 12345)
    g = {"pattern": "qty", "path": "."}
    _hook(proj, "pre_tool", tool="grep", input=g, call_id="g1")
    _hook(proj, "post_tool", tool="grep", input=g, call_id="g1",
          output="Found 2 matches\ndata.csv:\n  Line 1: name,qty\n\nnotes.md:\n  Line 1: Sum of qty: 12345\n")
    d = _hook(proj, "stop", final_text="Sum of qty: 12345.")
    assert d["action"] == "continue" and "12345" in d["reason"], d


def _rate_task(proj, value):
    (proj / "prices.csv").write_text("item,price\npen,2.50\ncup,4.00\nhat,13.50\n")
    (proj / "config.json").write_text('{"tax_rate": 0.10, "currency": "EUR"}\n')
    _hook(proj, "prompt", prompt="Using prices.csv and the tax rate in config.json, compute the total price "
                                 "of all items including tax and write just the number to total.txt.")
    for i, (tool, inp, out) in enumerate((("read", {"path": "prices.csv"}, (proj / "prices.csv").read_text()),
                                          ("bash", {"command": "cat config.json | grep tax_rate"}, "0.1\nEUR"))):
        _hook(proj, "pre_tool", tool=tool, input=inp, call_id=f"s{i}")
        _hook(proj, "post_tool", tool=tool, input=inp, call_id=f"s{i}", output=out)
    w = {"path": "total.txt", "content": f"{value}\n"}
    _hook(proj, "pre_tool", tool="write", input=w, call_id="w")
    (proj / "total.txt").write_text(f"{value}\n")
    _hook(proj, "post_tool", tool="write", input=w, call_id="w", output="ok")
    return _hook(proj, "stop", final_text=f"The total is {value}.")


def test_a_rate_applied_to_a_read_amount_counts_as_derived(proj):
    # real pi + Qwen2.5-3B run (2026-11-29): 22.00 = 20 × 1.10 typed after reading the 0.10 tax rate
    # was sent back twice as unsourced although it was right
    assert _rate_task(proj, "22.00")["action"] == "allow"


def test_a_made_up_total_is_still_sent_back(proj):
    d = _rate_task(proj, "23.70")
    assert d["action"] == "continue" and "23.70" in d["reason"], d
