import math
import unittest

from ops.redo.audit.independent_recompute_20261129.recompute import (
    clopper_pearson,
    mcnemar_exact_two_sided,
)


class TestIndependentRecompute(unittest.TestCase):
    def test_mcnemar_known_examples(self):
        # b=1,c=9：n=10，雙尾精確值 2*(C(10,0)+C(10,1))/2^10 = 22/1024。
        self.assertAlmostEqual(mcnemar_exact_two_sided(1, 9), 22 / 1024, places=12)
        # 完全無不一致資訊時 p=1。
        self.assertEqual(mcnemar_exact_two_sided(0, 0), 1.0)
        # b=13,c=29 是 confirm1 的彙總格，手算/二項式逐項相加為 0.01952047...。
        self.assertAlmostEqual(mcnemar_exact_two_sided(13, 29), 0.019520472782460274, places=12)

    def test_clopper_pearson_known_examples(self):
        lo, hi = clopper_pearson(1, 10)
        self.assertAlmostEqual(lo, 0.0025285787, places=8)
        self.assertAlmostEqual(hi, 0.4450161171, places=8)
        lo0, hi0 = clopper_pearson(0, 10)
        self.assertEqual(lo0, 0.0)
        self.assertAlmostEqual(hi0, 0.3084971078, places=8)
        lon, hin = clopper_pearson(10, 10)
        self.assertAlmostEqual(lon, 0.6915028922, places=8)
        self.assertEqual(hin, 1.0)


if __name__ == "__main__":
    unittest.main()
