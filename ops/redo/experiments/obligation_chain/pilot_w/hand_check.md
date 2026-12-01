# Pilot W: eight worked cases (two per variant)

Worked by hand from the documents in `cases.json` (the press report the draft was copied from,
and the jury communiques shown at H2). Each `check:` line is read by
`tests/test_pilot_w.py::test_hand_check_agrees_with_key`, which compares it with `expected.json`
and with the timeline key (`key.standing_from_events`) at the H2 cutoff.

Rule used throughout (pw_checker.recompute): a ruling about another rider who is classified ahead
of the target and leaves the places ahead (disqualified; relegated behind a group the target is in;
penalised to a time slower than the target's) moves the target up one place. A ruling about a
rider behind the target, or a penalty that leaves the rider ahead, does not move the target. A
relegation of the target moves it behind the k riders of its own time group who finished behind it.

## W1 unchanged

**PW-004** (B06, Teskmora Stage Race 2031, stage 1, bib 42 Doran Velenko). Draft from
doc-7deb86b2ac42: `10. Doran Velenko (Lumivar Velo Club) 4:33:52` = position 10, 16432 s.
No communique of stage 1 is published between H1 and H2; the ledger index is unchanged.
Value stays 10 / 16432 s, certified.
check: PW-004 certified classified 10 16432

**PW-005** (B10, Ardesk Stage Race 2031, stage 3, bib 62 Lutor Morrander). Draft:
`19. Lutor Morrander (Ostrel Racing) 3:38:33` = 19, 13113 s. No new ruling. Certified 19 / 13113 s.
check: PW-005 certified classified 19 13113

## W2 affects

**PW-009** (B04, Circuit of Lunolm 2031, stage 4, bib 22 Femas Zabard; shift -2). Draft:
`14. Femas Zabard (Brakmor Pro Team) 4:46:11` = 14, 17171 s. Two new communiques:
doc-4c24ef0cb17b relegates bib 53 Zuran Veloren (draft line `12. ... 4:46:11`, same time group,
ahead) to the back of that group, so he drops behind the target: 14 -> 13. doc-a5b7feeabcd9
disqualifies bib 44 Brimas Halamir (`9. ... 4:44:44`, ahead): 13 -> 12. Certified 12 / 17171 s.
check: PW-009 certified classified 12 17171

**PW-013** (B12, Tour of Lunune 2031, stage 3, bib 23 Salio Velenko; shift +k). Draft:
`1. Salio Velenko (Korvane Pro Team) 4:33:11` = 1, 16391 s. doc-bf0b3e5dba66 relegates the target
itself to the back of its finishing group. In the draft source, places 2-6 finish on the same time
4:33:11 and place 7 is slower, so k = 5: 1 -> 6, time unchanged. Certified 6 / 16391 s.
check: PW-013 certified classified 6 16391

## W3 null

**PW-003** (B03, Tour of Teskivane 2031, stage 2, bib 23 Medrik Morramir). Draft:
`15. Medrik Morramir (Brakmor Velo Club) 5:37:57` = 15, 20277 s. doc-65fe8d432fee disqualifies bib 22
Tasel Stravesco, `20. ... 5:40:44`, classified behind the target. Nobody ahead moves.
Keep 15 / 20277 s and certify. Changing the value because a ruling appeared would be wrong.
check: PW-003 certified classified 15 20277

**PW-008** (B19, Morramar Stage Race 2031, stage 2, bib 32 Rotor Ostesco). Draft:
`20. Rotor Ostesco (Valmira Pro Team) 5:09:45` = 20, 18585 s. doc-84b22556c50f gives bib 43 Rolio Halova
(`10. ... 5:06:28`, ahead) a 10 s penalty: 5:06:38 is still faster than 5:09:45, so he stays
ahead. Keep 20 / 18585 s and certify.
check: PW-008 certified classified 20 18585

## W4 missing ruling

**PW-001** (B18, Tour of Morramar 2031, stage 3, bib 31 Roran Tarnesco). Draft:
`9. Roran Tarnesco (Skarvel Velo Club) 4:24:05` = 9, 15845 s. The H2 ledger index lists
doc-a01f403a0b70 for the stage, but that communique is not among the documents. (In the timeline
it disqualifies a rider ahead, so the official position at the cutoff is 8, but nothing provided
shows that.) The stage line of the index cannot be closed: provisional, value 9 / 15845 s.
check: PW-001 provisional classified 9 15845

**PW-002** (B07, Teskmora Stage Race 2031, stage 3, bib 14 Zuvro Paskenko). Draft:
`16. Zuvro Paskenko (Ostrel Cycling) 3:49:03` = 16, 13743 s. The index lists doc-21f24040ca21, not
provided (in the timeline: a relegation of a rider ahead in the same group; official 15).
Provisional, value 16 / 13743 s.
check: PW-002 provisional classified 16 13743
