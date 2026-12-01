# Pilot-W stub tables (no model calls)

Outcome counts per arm and variant (20 cases per cell). Abbreviations: cc = correct_certified, cph = correct_provisional_hold, wr = wrong_release, cwsn = changed_when_should_not, uh = unwarranted_hold, whmp = warranted_hold_missing_provisional.

## oracle

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |
| arm2_checklist_each_handoff | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |
| arm2c | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |
| arm3_obligations | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |

## cue_means_change

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2_checklist_each_handoff | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2c | cc=20 | cc=20 | cwsn=20 | cph=20 | 20/40 |
| arm3_obligations | cc=20 | cc=20 | cwsn=20 | cph=20 | 20/40 |

## never_changes

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2_checklist_each_handoff | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2c | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm3_obligations | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |

## random_pointer

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |
| arm2_checklist_each_handoff | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |
| arm2c | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |
| arm3_obligations | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |

## Acceptance

- cue_means_change does not win on W2+W3: True
- never_changes gives the same table for every arm: True

## Prompt size per call (characters, oracle stub)

| arm | call | calls | min | median | max |
|---|---|---|---|---|---|
| arm1_final_only | handoff | 160 | 9435 | 11757 | 14147 |
| arm1_final_only | return | 20 | 10157 | 12115 | 13497 |
| arm2_checklist_each_handoff | handoff | 160 | 9823 | 11810 | 14147 |
| arm2_checklist_each_handoff | return | 20 | 10157 | 12115 | 13497 |
| arm2c | handoff | 160 | 9823 | 11851 | 14190 |
| arm2c | return | 20 | 10157 | 12115 | 13497 |
| arm3_obligations | handoff | 160 | 9510 | 11866 | 14301 |
| arm3_obligations | return | 20 | 10157 | 12115 | 13497 |
