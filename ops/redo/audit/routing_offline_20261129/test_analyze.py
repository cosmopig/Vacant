"""routing_offline_20261129/analyze.py 的小型單元測試（只用合成資料，不讀 runs/）。

跑法：python3 -m pytest ops/redo/audit/routing_offline_20261129/test_analyze.py -q
"""
import importlib.util
import os
import unittest

_SPEC = importlib.util.spec_from_file_location(
    "routing_offline_analyze", os.path.join(os.path.dirname(os.path.abspath(__file__)), "analyze.py"))
A = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(A)


def _cell(correct, visible_ok, calls=1, tokens=100, lat=1.0):
    return {"correct": correct, "visible_ok": visible_ok, "calls": calls, "tokens": tokens,
            "latency_s": lat, "mode": "non_thinking", "block": "x"}


def _row(s_ok, s_vis, b_ok, sc_ok=False, bset="s"):
    return {"set": bset, "task_id": f"t{id(object())}", "s_off": _cell(s_ok, s_vis, tokens=100),
            "s_conf": _cell(sc_ok, sc_ok, calls=2, tokens=200), "b_off": _cell(b_ok, b_ok, tokens=300),
            "b_conf": _cell(b_ok, b_ok), "s_mode": "non_thinking", "b_mode": "non_thinking"}


class TwoStage(unittest.TestCase):
    def setUp(self):
        self.rows = [
            _row(True, True, False),    # 小對：不觸發，沿用小 → 對
            _row(False, False, True),   # 觸發，大對 → 對
            _row(False, False, False),  # 觸發，大錯 → 錯
            _row(False, True, True),    # 假放行：小過可見但錯、大對 → 錯
        ]

    def test_counts(self):
        m = A.metrics(self.rows)
        d = m["two_stage_detail"]
        self.assertEqual(m["two_stage"]["correct_n"], 2)
        self.assertEqual(d["triggered_n"], 2)
        self.assertAlmostEqual(d["escalation_rate_e"], 0.5)
        self.assertEqual(d["big_correct_given_triggered_n"], 1)
        self.assertEqual(d["false_release_small_wrong_big_right_n"], 1)
        self.assertEqual(m["oracle_either_off"]["correct_n"], 3)
        self.assertEqual(m["table_2x2_off"], {"small_right_big_right": 0, "small_right_big_wrong": 1,
                                              "small_wrong_big_right": 2, "small_wrong_big_wrong": 1})

    def test_cost_adds_big_only_when_triggered(self):
        m = A.metrics(self.rows)
        self.assertAlmostEqual(m["two_stage"]["calls_per_task"], 1.5)
        self.assertAlmostEqual(m["two_stage"]["tokens_per_task"], (100 * 4 + 300 * 2) / 4)

    def test_bootstrap_deterministic(self):
        a = A.bootstrap(self.rows, b=200, seed=7)
        b = A.bootstrap(self.rows, b=200, seed=7)
        self.assertEqual(a, b)
        c = a["two_stage.rate"]
        self.assertLessEqual(c["lo"], 0.5)
        self.assertGreaterEqual(c["hi"], 0.5)


class Bounds(unittest.TestCase):
    def test_break_even(self):
        self.assertAlmostEqual(A.break_even_e(1.0, 3.0, 1.0), 0.5)
        self.assertEqual(A.break_even_e(1.0, 1.0, 0.0), 0.0)
        self.assertIsNone(A.break_even_e(1.0, 0.0, 0.0))

    def test_count_bounds(self):
        self.assertEqual(A.count_bounds(2, 4, 5), {"lower": 4, "upper": 5, "indep_expect": 2 + 3 * 4 / 5})
        self.assertEqual(A.count_bounds(0, 0, 5)["upper"], 0)
        self.assertEqual(A.count_bounds(5, 0, 5)["lower"], 5)
        with self.assertRaises(ValueError):
            A.count_bounds(6, 0, 5)

    def test_percentile(self):
        self.assertEqual(A.percentile([3, 1, 2], 0.5), 2)
        self.assertAlmostEqual(A.percentile([0, 10], 0.25), 2.5)


if __name__ == "__main__":
    unittest.main()
