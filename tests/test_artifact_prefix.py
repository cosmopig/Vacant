"""--artifact 收 `vacant submit` 印出來的 12 碼（或任何 >=8 碼、唯一的前綴）；不唯一 ⇒ 錯誤，不猜。"""
import json

import pytest

from vacant_network.intake.cli import main


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    p = tmp_path / "proj"
    (p / "data").mkdir(parents=True)
    (p / "data" / "sales.csv").write_text("region,amount\nN,10\nS,32\n")
    monkeypatch.chdir(p)
    assert main(["contract", "quick", "--deliverable", "report.md", "--input", "data/sales.csv",
                 "--total", "amount", "--lock"]) == 0
    return p


def _submit(capsys) -> str:
    main(["submit", "--json"])
    out = capsys.readouterr().out
    return json.loads(out[out.index("{"):])["artifact_sha256"]


def test_twelve_char_prefix_releases_and_unknown_prefix_is_a_plain_error(proj, capsys):
    (proj / "report.md").write_text("# R\nTotal: 42\n")
    full = _submit(capsys)
    assert main(["release", "--artifact", full[:12]]) == 0
    assert "RELEASED" in capsys.readouterr().out
    assert main(["release", "--artifact", "deadbeef"]) == 2
    assert "no submitted candidate of this task starts with deadbeef" in capsys.readouterr().err


def test_short_or_ambiguous_prefix_is_refused(proj, capsys):
    (proj / "report.md").write_text("# R\nTotal: 42\n")
    a = _submit(capsys)
    (proj / "report.md").write_text("# R\nTotal: 42\nmore\n")
    b = _submit(capsys)
    assert main(["release", "--artifact", a[:7]]) == 2           # < 8: not an id at all
    assert "not an artifact id" in capsys.readouterr().err
    cand = proj.parent / "vh"
    # force an ambiguity: copy a's manifest under a name sharing b's 8-char prefix
    store = next(cand.rglob("candidates"))
    fake = b[:8] + a[8:]
    (store / f"{fake}.json").write_text((store / f"{a}.json").read_text())
    assert main(["release", "--artifact", b[:8]]) == 2
    assert "matches 2 candidates" in capsys.readouterr().err


def test_submit_with_a_file_name_explains_itself(proj, capsys):
    assert main(["submit", "report.md"]) == 2
    assert "does not take file names" in capsys.readouterr().err
