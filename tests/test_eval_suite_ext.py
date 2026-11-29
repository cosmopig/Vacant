"""The extended Colab suite's oracles accept a reference answer and reject the untouched project and
known wrong answers (so a result row means what it says)."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "eval" / "colab"))
import golden  # noqa: E402
import suite_ext as S  # noqa: E402


def _apply(p, files):
    for n, c in files.items():
        (p / n).parent.mkdir(parents=True, exist_ok=True)
        (p / n).write_text(c)


@pytest.mark.parametrize("task", sorted(S.TASKS))
def test_oracle_rejects_setup_and_accepts_golden(task, tmp_path):
    p = S.setup(task, tmp_path)
    assert not S.oracle(task, p)
    _apply(p, golden.GOLDEN[task])
    assert S.oracle(task, p)


@pytest.mark.parametrize("task", sorted(golden.WRONG))
def test_oracle_rejects_known_wrong(task, tmp_path):
    p = S.setup(task, tmp_path)
    _apply(p, golden.WRONG[task])
    assert not S.oracle(task, p)


def test_every_task_has_a_golden_answer():
    assert set(golden.GOLDEN) == set(S.TASKS) and len(S.TASKS) == 20
