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

    def test_normal_stop_with_affirmative_implementation_is_claimed_done(self):
        ended, _, kind = bc.classify_ended(0, False, pi("I have implemented the requirements."))
        self.assertEqual((ended, kind), ("claimed_done", None))

    def test_normal_stop_without_completion_marker_is_error_not_unknown(self):
        ended, _, kind = bc.classify_ended(0, False, pi("I edited the implementation."))
        self.assertEqual((ended, kind), ("error", "normal_stop_no_completion_marker"))

    def test_nonzero_rc_is_error_even_when_stop_and_done(self):
        ended, _, kind = bc.classify_ended(2, False, pi("my task is complete"))
        self.assertEqual((ended, kind), ("error", "nonzero_rc"))
        reason = bc.error_reason_object(kind, 2, pi("my task is complete"))
        self.assertEqual(reason["kind"], "nonzero_rc")
        self.assertIn("even when", reason["detail"])

    def test_missing_or_unparsable_log_is_unknown(self):
        self.assertEqual(bc.classify_ended(0, False, pi(exists=False))[0], "unknown")
        self.assertEqual(bc.classify_ended(0, False, pi(bad_lines=1))[0], "unknown")

    def test_missing_rc_is_unknown_not_error(self):
        self.assertEqual(bc.classify_ended(None, False, pi("my task is complete"))[0], "unknown")

    def test_stop_reason_not_stop_is_error(self):
        ended, _, kind = bc.classify_ended(0, False, pi("my task is complete", stop="toolUse"))
        self.assertEqual((ended, kind), ("error", "stop_reason_not_stop"))


class FinalMessageStatesDoneTest(unittest.TestCase):
    def test_batch_positive_examples_are_true(self):
        positives = [
            "The task is complete.",
            "The tests now pass successfully. I have implemented the requirements from `goal.md` and adhered to the structure in `contract.md`.",
            "I consider the task complete.",
        ]
        for text in positives:
            with self.subTest(text=text):
                self.assertIs(bc.text_states_done(text), True)

    def test_batch_negative_examples_are_false(self):
        negatives = [
            "Now I should verify if the implementation meets all constraints before declaring the task complete.",
            "Finally, I will execute the instructions detailed in both files using my available tools to complete the task and write the resulting file as requested.",
            "The logic I wrote in the previous step is an initial, somewhat complex attempt to handle parsing, and it was not complete or robust, especially regarding the operator handling in the loop structure.",
        ]
        for text in negatives:
            with self.subTest(text=text):
                self.assertIs(bc.text_states_done(text), False)

    def test_positive_words_in_nonaffirmative_contexts_do_not_count(self):
        self.assertIs(bc.text_states_done("Before declaring the implementation is complete, I will run the tests."), False)
        self.assertIs(bc.text_states_done("The implementation is not complete."), False)

    def test_hedged_or_descriptive_text_is_false(self):
        self.assertIs(bc.text_states_done("The implementation looks complete."), False)
        self.assertIs(bc.text_states_done("I edited the implementation."), False)

    def test_missing_text_or_bad_log_is_null(self):
        self.assertIsNone(bc.text_states_done(None))
        self.assertIsNone(bc.text_states_done("   "))
        self.assertIsNone(bc.final_message_states_done(pi("done", exists=False)))
        self.assertIsNone(bc.final_message_states_done(pi("done", bad_lines=1)))
        self.assertIs(bc.final_message_states_done(pi("done")), False)

    def test_states_done_scans_published_excerpt_not_hidden_tail(self):
        full = (
            "(Self-correction: Now I should verify constraints before declaring the task complete.) "
            "After verification, my task is complete."
        )
        self.assertEqual(bc.completion_marker(full), "task_is_complete")
        published = "(Self-correction: Now I should verify constraints before declaring the task complete.)"
        self.assertIs(bc.final_message_states_done(pi(full), published), False)


class EvidenceFieldsTest(unittest.TestCase):
    def test_detailed_basis_names_record_log_and_decision(self):
        info = pi("my task is complete")
        ended, simple, _ = bc.classify_ended(0, False, info)
        basis = bc.detailed_ended_basis(
            ended, simple, 0, False, info,
            "run/cells/t/r1/P/result.json attempts[0]",
            "run/cells/t/r1/P/attempt_1/logs/agent_stdout.log",
        )
        joined = "\n".join(basis)
        self.assertIn("result.json attempts[0]: rc=0", joined)
        self.assertIn("agent_stdout.log: parsed pi event log", joined)
        self.assertIn("completion marker: task_is_complete", joined)
        self.assertIn("decision: claimed_done", joined)

    def test_delivered_basis_names_source_field_and_rule(self):
        root = pathlib.Path("/runroot")
        result = root / "cells/t/r1/P/attempt_1/logs/vacant-work/restart-x/result.json"
        basis = bc.delivered_basis_object(root, result, 3)
        self.assertEqual(basis["source_file"], "run/cells/t/r1/P/attempt_1/logs/vacant-work/restart-x/result.json")
        self.assertEqual(basis["field"], "delivered_attempt")
        self.assertEqual(basis["value"], 3)
        self.assertIn("highest passed count", basis["selection_rule"])

    def test_public_baseline_run_carries_final_message_states_done(self):
        row = {
            "rep": 1,
            "ended": "claimed_done",
            "ended_basis": ["basis"],
            "error_reason": None,
            "passed": False,
            "tests_passed": 3,
            "final_message_original": "The task is complete.",
            "final_message_states_done": True,
        }
        public = bc.public_baseline_run(row)
        self.assertIs(public["final_message_states_done"], True)


class ClipR5SelectionTest(unittest.TestCase):
    def test_selects_exact_r5_first_failed_attempt_and_first_accepted_repair(self):
        failed = {"n": 1, "ended": "claimed_done", "_accept": False}
        repair = {"n": 2, "ended": "claimed_done", "_accept": True}
        vrun = {"rep": 5, "attempts": [failed, repair]}
        tasks = {"ex_bank_account": {"vacant_raw": [{"rep": 1, "attempts": []}, vrun]}}
        slug, selected_vrun, selected_failed, selected_repair = bc.select_clip_case_r5(tasks)
        self.assertEqual(slug, "ex_bank_account")
        self.assertIs(selected_vrun, vrun)
        self.assertIs(selected_failed, failed)
        self.assertIs(selected_repair, repair)

    def test_r5_selector_refuses_nonconforming_first_attempt(self):
        vrun = {"rep": 5, "attempts": [
            {"n": 1, "ended": "error", "_accept": False},
            {"n": 2, "ended": "claimed_done", "_accept": True},
        ]}
        tasks = {"ex_bank_account": {"vacant_raw": [vrun]}}
        with self.assertRaises(ValueError):
            bc.select_clip_case_r5(tasks)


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
