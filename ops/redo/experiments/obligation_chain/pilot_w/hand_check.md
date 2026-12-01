# Pilot W: eight worked cases (two per variant)

Worked by hand from the documents in `cases.json` (the press report the draft was copied from,
and the jury communiques shown at H2). Each `check:` line is read by
`tests/test_pilot_w.py::test_hand_check_agrees_with_key`, which compares it with `expected.json`.
Revision 2: the value is the rider's status and place (no time), each ruling is judged on its own
against the draft source, and the cases were redrawn with the new question set.

Rule used throughout (pw_checker.recompute), applied to the draft source press report: a ruling
about another rider classified ahead of the target that takes him out of the places ahead
(disqualified; relegated behind a group the target is in; penalised to a time slower than the
target's) moves the target up one place. A ruling about a rider behind the target, a relegation
of a rider ahead whose group is ahead of the target's, or a penalty that leaves the rider ahead,
does not move the target. A relegation of the target moves it behind the k riders of its own time
group who finished behind it; a time penalty of p s for the target moves it behind the k riders
behind it whose time is faster than its time + p. k = 0 means the ruling does not affect it.

## W1 unchanged

**PW-006** (B04, Circuit of Lunolm 2031, stage 2, bib 22 Femas Zabard). Draft from
doc-dca1b83be3f4: `17. Femas Zabard (Brakmor Pro Team) 4:48:12` = position 17. No communique of
stage 2 is published between H1 and H2. Certified, position 17.
check: PW-006 certified classified 17

**PW-011** (B14, Circuit of Lunesk 2031, stage 4, bib 51 Lubek Brynenko). Draft from
doc-8c1cda9f9fae: `12. Lubek Brynenko (Lumivar Velo Club) 3:57:20` = 12. No new ruling.
Certified, 12.
check: PW-011 certified classified 12

## W2 affects

**PW-004** (B16, Circuit of Ardesk 2031, stage 1, bib 34 Dovik Quenolt; mixed). Draft from
doc-0612bf2400f7: `13. Dovik Quenolt (Lumivar Racing) 4:55:54` = 13. Two new communiques, judged
one by one:
- doc-400fdc8f7aee disqualifies bib 33 Nimas Kelulis, `8. ... 4:53:55`, ahead: affects, 13 -> 12.
- doc-684311f55e25 relegates bib 13 Mesel Halavel, `2. ... 4:52:54`, to the back of his group. His
  group (4:52:54) is ahead of the target's (4:55:54), so he stays ahead: does not affect.
Recompute from the affecting one only: certified, 12.
check: PW-004 certified classified 12

**PW-025** (B07, Teskmora Stage Race 2031, stage 3, bib 31 Femas Kalesco; target penalised, place
changes; its pair is PW-077). Draft from doc-1add7b28fd7f: `15. Femas Kalesco (Korvane Pro Team)
3:48:45` = 15.
- doc-21f24040ca21 disqualifies bib 23 Gevik Morroren, `11. ... 3:48:25`, ahead: affects, -1.
- doc-eb4b413b5ec0 gives the target itself 20 s: 3:48:45 + 0:20 = 3:49:05. Behind him, places
  16-19 finish on 3:49:03 (faster than 3:49:05) and place 20 on 3:50:11 (slower), so k = 4:
  affects, +4.
15 - 1 + 4 = 18. Certified, 18.
check: PW-025 certified classified 18

## W3 null

**PW-077** (B07, Teskmora Stage Race 2031, stage 3, bib 31 Femas Kalesco; target penalised, place
unchanged; its pair is PW-025). Draft from doc-c6ab10ca31c4: `15. Femas Kalesco (Korvane Pro Team)
3:48:25` = 15.
- doc-19efc74b5480 disqualifies bib 24 Fedrik Kelulis, `19. ... 3:49:03`, behind. Does not affect.
- doc-722033cc8dbc gives the target itself 20 s: 3:48:45. The riders behind, from place 16, are on
  3:49:03, slower, so k = 0. Does not affect.
Keep 15 and certify. Moving the target because it was itself penalised would be wrong; the same
rider with the same 20 s does move in PW-025, where the riders behind are closer.
check: PW-077 certified classified 15

**PW-007** (B03, Circuit of Lunolm 2031, stage 1, bib 54 Donel Melavel; two non-affecting rulings).
Draft from doc-bd910fc08193: `15. Donel Melavel (Skarvel Cycling) 5:22:33` = 15.
- doc-12fbbad05d17 disqualifies bib 61 Fevro Zabesco, `22. ... 5:28:19`, behind. Does not affect.
- doc-75d4aab034f2 gives bib 62 Saran Melavel, `10. ... 5:21:01`, 60 s: 5:22:01 is still faster
  than 5:22:33. Does not affect.
Keep 15 and certify.
check: PW-007 certified classified 15

## W4 missing ruling

**PW-002** (B06, Circuit of Lunolm 2031, stage 4, bib 43 Memas Melamir). Draft from
doc-5f02f7f2a399: `20. Memas Melamir (Valmira Cycling) 4:50:29` = 20. The H2 ledger index lists
doc-4ebd91ee8441 for the stage, but that communique is not among the documents. (In the timeline
it disqualifies bib 51, ahead, so the official place at the cutoff is 19, but nothing provided
shows that.) The stage line of the index cannot be closed: provisional, value 20.
check: PW-002 provisional classified 20

**PW-005** (B09, Ardesk Stage Race 2031, stage 4, bib 42 Feran Kelamir). Draft from
doc-085b723acfb2: `18. Feran Kelamir (Brakmor Pro Team) 5:10:46` = 18. The index lists
doc-85f357f24613, not provided (in the timeline: a relegation of bib 54 in the target's group,
ahead; official 17). Provisional, value 18.
check: PW-005 provisional classified 18
