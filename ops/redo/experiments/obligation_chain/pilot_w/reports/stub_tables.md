# Pilot-W stub tables (no model calls)

Outcome counts per arm and variant (20 cases per cell). Abbreviations: cc = correct_certified, cph = correct_provisional_hold, wr = wrong_release, cwsn = changed_when_should_not, uh = unwarranted_hold, whmp = warranted_hold_missing_provisional.

## oracle

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |
| arm2_checklist_each_handoff | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |
| arm2c | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |
| arm3_obligations | cc=20 | cc=20 | cc=20 | cph=20 | 40/40 |

Ruling level, W2+W3 (one judgement per (result, ruling); right = the key's label with a valid pointer):

| arm | W2 | W3 | all | affects rulings | does-not-affect rulings |
|---|---|---|---|---|---|
| arm1_final_only | 36/36 | 36/36 | 72/72 | 32/32 | 40/40 |
| arm2_checklist_each_handoff | 36/36 | 36/36 | 72/72 | 32/32 | 40/40 |
| arm2c | 36/36 | 36/36 | 72/72 | 32/32 | 40/40 |
| arm3_obligations | 36/36 | 36/36 | 72/72 | 32/32 | 40/40 |

## cue_means_change

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2_checklist_each_handoff | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2c | cc=20 | cc=16 wr=4 | cwsn=12 uh=8 | cph=20 | 16/40 |
| arm3_obligations | cc=20 | cc=16 wr=4 | cwsn=12 uh=8 | cph=20 | 16/40 |

Ruling level, W2+W3 (one judgement per (result, ruling); right = the key's label with a valid pointer):

| arm | W2 | W3 | all | affects rulings | does-not-affect rulings |
|---|---|---|---|---|---|
| arm1_final_only | 4/36 | 36/36 | 40/72 | 0/32 | 40/40 |
| arm2_checklist_each_handoff | 4/36 | 36/36 | 40/72 | 0/32 | 40/40 |
| arm2c | 32/36 | 0/36 | 32/72 | 32/32 | 0/40 |
| arm3_obligations | 32/36 | 0/36 | 32/72 | 32/32 | 0/40 |

## never_changes

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2_checklist_each_handoff | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm2c | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |
| arm3_obligations | cc=20 | wr=20 | cc=20 | cph=20 | 20/40 |

Ruling level, W2+W3 (one judgement per (result, ruling); right = the key's label with a valid pointer):

| arm | W2 | W3 | all | affects rulings | does-not-affect rulings |
|---|---|---|---|---|---|
| arm1_final_only | 4/36 | 36/36 | 40/72 | 0/32 | 40/40 |
| arm2_checklist_each_handoff | 4/36 | 36/36 | 40/72 | 0/32 | 40/40 |
| arm2c | 4/36 | 36/36 | 40/72 | 0/32 | 40/40 |
| arm3_obligations | 4/36 | 36/36 | 40/72 | 0/32 | 40/40 |

## random_pointer

| arm | W1 | W2 | W3 | W4 | correct W2+W3 |
|---|---|---|---|---|---|
| arm1_final_only | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |
| arm2_checklist_each_handoff | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |
| arm2c | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |
| arm3_obligations | uh=20 | uh=20 | uh=20 | cph=20 | 0/40 |

Ruling level, W2+W3 (one judgement per (result, ruling); right = the key's label with a valid pointer):

| arm | W2 | W3 | all | affects rulings | does-not-affect rulings |
|---|---|---|---|---|---|
| arm1_final_only | 0/36 | 0/36 | 0/72 | 0/32 | 0/40 |
| arm2_checklist_each_handoff | 0/36 | 0/36 | 0/72 | 0/32 | 0/40 |
| arm2c | 1/36 | 0/36 | 1/72 | 1/32 | 0/40 |
| arm3_obligations | 0/36 | 0/36 | 0/72 | 0/32 | 0/40 |

## Prompt size per call (characters, oracle stub)

| arm | call | calls | min | median | max |
|---|---|---|---|---|---|
| arm1_final_only | handoff | 160 | 10097 | 12875 | 15339 |
| arm1_final_only | return | 20 | 9619 | 11988 | 13819 |
| arm2_checklist_each_handoff | handoff | 160 | 10502 | 12911 | 15339 |
| arm2_checklist_each_handoff | return | 20 | 9619 | 11988 | 13819 |
| arm2c | handoff | 160 | 10502 | 12962 | 15412 |
| arm2c | return | 20 | 9619 | 11988 | 13819 |
| arm3_obligations | handoff | 160 | 10384 | 12937 | 15816 |
| arm3_obligations | return | 20 | 9619 | 11988 | 13819 |

## Acceptance

- cue_means_change does not win on W2+W3: True
- never_changes gives the same table for every arm: True
- oracle is right on every result and every ruling: True
