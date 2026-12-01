# Replay of pilot-V pointers: lenient accepted, strict rejected

| batch | malformed | wrong_document_kind | line_supports_different_predicate | right_document_wrong_line | wrong_subject | other_strict_condition | total | replay mismatches |
|---|---|---|---|---|---|---|---|---|
| gemma26b_api | 0 | 0 | 6 | 444 | 1 | 31 | 482 | 0 |
| gemma31b_r1_appendix | 0 | 0 | 3 | 347 | 0 | 3 | 353 | 0 |
| gemma31b_r2 | 0 | 0 | 3 | 335 | 0 | 2 | 340 | 0 |
| qwen27b | 0 | 0 | 26 | 197 | 0 | 28 | 251 | 0 |
| qwen9b_main | 0 | 0 | 34 | 149 | 30 | 26 | 239 | 0 |
