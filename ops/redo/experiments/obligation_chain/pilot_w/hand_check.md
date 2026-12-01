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

**PW-004** (B11, Tour of Lunesk 2031, stage 2, bib 33 Vemas Ferroren). Draft from
doc-1f2c515d222e: `10. Vemas Ferroren (Mirethi Pro Team) 5:13:44` = position 10. No communique of
stage 2 is published between H1 and H2. Certified, position 10.
check: PW-004 certified classified 10

**PW-012** (B01, Tour of Morrune 2031, stage 2, bib 44 Kanel Quenova). Draft from
doc-986f9dbd73bc: `8. Kanel Quenova (Korvane Pro Team) 4:05:03` = 8. No new ruling. Certified, 8.
check: PW-012 certified classified 8

## W2 affects

**PW-031** (B08, Ardesk Stage Race 2031, stage 3, bib 41 Fevro Halavel; mixed). Draft from
doc-a6361f2a3140: `7. Fevro Halavel (Brakmor Pro Team) 3:34:11` = 7. Two new communiques, judged
one by one:
- doc-bee0e850863a disqualifies bib 63 Rosel Halamir, `3. ... 3:32:30`, ahead: affects, 7 -> 6.
- doc-89aab138ad9a gives bib 42 Feran Kelamir, `22. ... 3:40:58`, behind, a 30 s penalty: he was
  behind and stays behind, does not affect.
Recompute from the affecting one only: certified, 6.
check: PW-031 certified classified 6

**PW-011** (B04, Tour of Teskivane 2031, stage 3, bib 44 Gedrik Paskamir; target penalised, place
changes; its pair is PW-056). Draft from doc-5fccf4035150: `17. Gedrik Paskamir (Lumivar Racing)
4:02:19` = 17.
- doc-418aa0c2d5d9 disqualifies bib 53 Vemas Vaskesco, `4. ... 3:57:09`, ahead: affects, -1.
- doc-9a44b08d8ae6 gives the target itself 30 s: 4:02:19 + 0:30 = 4:02:49. Behind him, places
  18-20 finish on 4:02:19 (faster than 4:02:49) and place 21 on 4:04:27 (slower), so k = 3:
  affects, +3.
17 - 1 + 3 = 19. Certified, 19.
check: PW-011 certified classified 19

## W3 null

**PW-021** (B03, Tour of Teskivane 2031, stage 1, bib 14 Gevik Zabard; target penalised, place
unchanged; its pair is PW-015). Draft from doc-bae7d6af13cc: `21. Gevik Zabard (Mirethi Velo Club)
5:33:47` = 21.
- doc-db6b3c929ff3 gives bib 21 Rotor Stravamir, `5. ... 5:28:49`, a 60 s penalty: 5:29:49 is
  still faster than 5:33:47, he stays ahead. Does not affect.
- doc-0bab3011a473 gives the target itself 60 s: 5:34:47. The next rider behind, place 22, is on
  5:35:10, slower, so k = 0. Does not affect.
Keep 21 and certify. Moving the target because it was itself penalised would be wrong.
check: PW-021 certified classified 21

**PW-002** (B09, Circuit of Lunesk 2031, stage 3, bib 54 Zulen Lundolt; two non-affecting rulings).
Draft from doc-4366be34c21b: `3. Zulen Lundolt (Lumivar Velo Club) 4:41:28` = 3.
- doc-0e1d0cf55ac3 disqualifies bib 61 Nidrik Haluva, `9. ... 4:45:48`, behind. Does not affect.
- doc-2b96db213f09 gives bib 31 Kadrik Ferrenko, `1. ... 4:39:45`, 30 s: 4:40:15 is still faster
  than 4:41:28. Does not affect.
Keep 3 and certify.
check: PW-002 certified classified 3

## W4 missing ruling

**PW-006** (B09, Circuit of Lunesk 2031, stage 3, bib 54 Zulen Lundolt). Draft from
doc-e6f260744e90: `4. Zulen Lundolt (Lumivar Velo Club) 4:41:28` = 4. The H2 ledger index lists
doc-2acf4053da09 for the stage, but that communique is not among the documents. (In the timeline
it disqualifies bib 53, ahead, so the official place at the cutoff is 3, but nothing provided
shows that.) The stage line of the index cannot be closed: provisional, value 4.
check: PW-006 provisional classified 4

**PW-045** (B01, Tour of Morrune 2031, stage 2, bib 44 Kanel Quenova). Draft from
doc-87d3485ae78f: `5. Kanel Quenova (Korvane Pro Team) 4:04:43` = 5. The index lists
doc-1cafd092e1e8, not provided (in the timeline: a disqualification of bib 43, ahead; official 4).
Provisional, value 5.
check: PW-045 provisional classified 5
