#!/usr/bin/env python3
"""build_cases.py 的小型單元測試（合成資料，零模型呼叫）。"""
from __future__ import annotations

import importlib.util
import pathlib
import sys
import unittest

MODULE_PATH = pathlib.Path(__file__).with_name("build_cases.py")
spec = importlib.util.spec_from_file_location("exhibit_build_cases", MODULE_PATH)
bc = importlib.util.module_from_spec(spec)
sys.modules["exhibit_build_cases"] = bc
spec.loader.exec_module(bc)


def pi(text="done", stop="stop", calls=1, exists=True, bad_lines=0):
    return {
        "exists": exists,
        "bad_lines": bad_lines,
        "assistant_calls": calls,
        "last_stop_reason": stop,
        "last_text": text,
        "models": ["m"],
        "agent_end": True,
        "agent_settled": True,
    }


class EndedClassificationTest(unittest.TestCase):
    def test_timeout_wins_over_final_text(self):
        ended, basis, _ = bc.classify_ended(-9, True, pi("my task is complete"))
        self.assertEqual(ended, "timeout")
        self.assertIn("attempt.timed_out=true", basis)

    def test_normal_stop_with_completion_marker_is_claimed_done(self):
        ended, basis, kind = bc.classify_ended(0, False, pi("my task is complete"))
        self.assertEqual((ended, kind), ("claimed_done", None))
        self.assertIn("completion marker: task_is_complete", basis)

    def test_normal_stop_without_completion_marker_is_error_not_unknown(self):
        ended, _, kind = bc.classify_ended(0, False, pi("I edited the implementation."))
        self.assertEqual((ended, kind), ("error", "normal_stop_no_completion_marker"))

    def test_nonzero_rc_is_error(self):
        ended, _, kind = bc.classify_ended(2, False, pi("my task is complete"))
        self.assertEqual((ended, kind), ("error", "nonzero_rc"))

    def test_missing_or_unparsable_log_is_unknown(self):
        self.assertEqual(bc.classify_ended(0, False, pi(exists=False))[0], "unknown")
        self.assertEqual(bc.classify_ended(0, False, pi(bad_lines=1))[0], "unknown")

    def test_stop_reason_not_stop_is_error(self):
        ended, _, kind = bc.classify_ended(0, False, pi("my task is complete", stop="toolUse"))
        self.assertEqual((ended, kind), ("error", "stop_reason_not_stop"))


class FinalMessageStatesDoneTest(unittest.TestCase):
    def test_fixed_done_words_are_true(self):
        self.assertIs(bc.text_states_done("I implemented the solution."), True)
        self.assertIs(bc.text_states_done("The task is complete."), True)
        self.assertIs(bc.text_states_done("已完成"), True)

    def test_no_fixed_done_word_is_false(self):
        self.assertIs(bc.text_states_done("Tests still fail; I will stop here."), False)

    def test_missing_text_or_bad_log_is_null(self):
        self.assertIsNone(bc.text_states_done(None))
        self.assertIsNone(bc.text_states_done("   "))
        self.assertIsNone(bc.final_message_states_done(pi("done", exists=False)))
        self.assertIsNone(bc.final_message_states_done(pi("done", bad_lines=1)))
        self.assertIs(bc.final_message_states_done(pi("done")), True)


class SanitizerAndParserTest(unittest.TestCase):
    def test_sanitizer_redacts_path_and_email_without_keeping_original(self):
        san = bc.Sanitizer()
        out = san.clean("write /tmp/example.py then mail a@example.com")
        self.assertNotIn("/tmp/example.py", out)
        self.assertNotIn("a@example.com", out)
        self.assertEqual(out.count(bc.REDACTION), 2)
        self.assertEqual(sum(san.counts.values()), 2)

    def test_unittest_parser_extracts_failed_test_and_assertion(self):
        output = """======================================================================
FAIL: test_example (example_test.ExampleTest.test_example)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "example_test.py", line 3, in test_example
    self.assertEqual(2, 1)
AssertionError: 2 != 1

----------------------------------------------------------------------
Ran 3 tests in 0.001s

FAILED (failures=1)
"""
        parsed = bc.parse_unittest_output(output)
        self.assertEqual(parsed["tests_run"], 3)
        self.assertEqual(parsed["tests_passed"], 2)
        self.assertEqual(parsed["failed_tests"][0]["name"], "test_example")
        self.assertEqual(parsed["failed_tests"][0]["behavior"], "AssertionError: 2 != 1")

    def test_output_scan_allows_command_tmp_but_not_home_absolute(self):
        self.assertEqual(bc.output_forbidden_hits("bwrap --tmpfs /tmp"), 0)
        self.assertEqual(bc.output_forbidden_hits("prefix " + "/" + "home/u/file"), 1)


if __name__ == "__main__":
    unittest.main()
