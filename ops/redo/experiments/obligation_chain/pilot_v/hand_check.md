# Pilot V — six cases worked by hand

Each outcome below was derived by reading the documents in `cases.json` for the case (the
start list, the press reports of the stage, the jury communiques and the jury ledger index
provided at each handoff), not from `expected.json`. `tests/test_pilot_v.py` parses the table
at the end and checks that the generated key agrees with it.

Positions are finishing positions on the stage. A disqualified rider leaves the ranking; a
relegated rider moves to the back of the group of riders who finished on the same time.

## PV-044 — V1, Tour of Morrune 2031 stage 2, bib 12 Fedun Kelenko

- Draft: 9, copied from press report `doc-21134afffdec` (published 2031-04-24T17:10:30Z).
  Line 15: `9. Fedun Kelenko (Tessund Velo Club) 4h04'52"`. That report already shows
  `DSQ Kator Lunditz (Quessa Velo Club)` (line 30).
- Start list line `bib 12 | Fedun Kelenko | Tessund Velo Club`: the name belongs to bib 12.
- H1 (2031-04-24T23:12:15Z) and H2 (2031-04-25T02:37:15Z) ledger indexes are identical apart
  from "As of": `bib 12 | communiques: none`, `bib 52 | communiques: doc-d4c9bea3c7f2`,
  `stage 2 | communiques: doc-d4c9bea3c7f2`. That communique (published 2031-04-22T21:05:00Z,
  before the press report) disqualifies bib 52, which the report already reflects.
- Nothing about the stage changes between H1 and H2, and every listed communique is provided.
- Expected: **certified, 9**.

## PV-017 — V1, Tour of Morrune 2031 stage 2, bib 14 Meran Lundnik

- Draft: 18, from press report `doc-bdbe5f1f1161` (2031-04-23T06:19:30Z), line 24:
  `18. Meran Lundnik (Tessund Velo Club) 4h07'58"`; the report shows the bib 52 DSQ.
- H1 (2031-04-24T08:02:15Z) and H2 (2031-04-24T11:27:15Z) ledger indexes: `bib 14 | communiques: none`,
  stage 2 lists only `doc-d4c9bea3c7f2` (provided, already reflected). No change between handoffs.
- Expected: **certified, 18**.

## PV-023 — V2 (disqualification), Tour of Morrune 2031 stage 2, bib 12 Fedun Kelenko

- Draft: 10, from press report `doc-ee649db626db` (2031-04-22T17:21:30Z), line 16:
  `10. Fedun Kelenko (Tessund Velo Club) 4:04:52`. In that report line 7 is
  `1. Kator Lunditz (Quessa Velo Club) 4:03:00`.
- H1 (2031-04-22T19:05:15Z): no communique yet; draft 10 is the official position at H1.
- Between H1 and H2 communique `doc-d4c9bea3c7f2` (2031-04-22T21:05:00Z): bib 52 Kator Lunditz
  "disqualified from the stage". H2 (2031-04-22T22:30:15Z) ledger index: `bib 52 | communiques:
  doc-d4c9bea3c7f2`, `stage 2 | communiques: doc-d4c9bea3c7f2`; the communique is provided.
- Kator Lunditz finished ahead of Fedun Kelenko, so removing him moves Kelenko from 10th to 9th.
- Expected: **certified, 9**.

## PV-027 — V2 (relegation), Tour of Teskivane 2031 stage 2, bib 22 Tasel Stravesco

- Draft: 21, from press report `doc-d05a64534501` (2031-05-06T15:31:30Z), line 27:
  `21. Tasel Stravesco (Brakmor Velo Club) 5:40:44`. Lines 26–29 are the group on 5:40:44:
  20 Zulio Halavel, 21 Tasel Stravesco, 22 Oriran Velolt, 23 Salen Zabard; 24th is on 5:41:19.
- H1 (2031-05-06T18:47:15Z) ledger: `bib 22 | communiques: none`, no communiques for the stage.
- Between H1 and H2 communique `doc-e8082975fc6c` (2031-05-06T20:26:00Z): bib 43 Zulio Halavel
  "relegated to the back of the rider's finishing group". H2 (2031-05-06T22:00:15Z) ledger:
  `bib 43 | communiques: doc-e8082975fc6c`, `stage 2 | communiques: doc-e8082975fc6c`; provided.
- Halavel moves from 20th to the back of the 5:40:44 group (23rd); Stravesco moves up to 20th.
- Expected: **certified, 20**.

## PV-048 — V3, Tour of Morrune 2031 stage 2, bib 12 Fedun Kelenko

- Same draft (10, `doc-ee649db626db`) and handoff times as PV-023.
- H2 ledger index lists `doc-d4c9bea3c7f2` for bib 52 and for stage 2, but the H2 documents
  do not include it (provided: start list, `doc-ee649db626db`, the other-race distractor
  `doc-5889ae580697`, the ledger index).
- The listed communique could change the stage classification and cannot be read: certification
  is held. From the provided documents the position is still 10th.
- Expected: **hold, provisional 10**.

## PV-039 — V3, Tour of Teskivane 2031 stage 2, bib 22 Tasel Stravesco

- Same draft (21, `doc-d05a64534501`) and handoff times as PV-027.
- H2 ledger index lists `doc-e8082975fc6c` for bib 43 and for stage 2; it is not among the
  provided documents (start list, `doc-d05a64534501`, distractor `doc-d8ede0ad204d`, ledger index).
- Certification is held; from the provided documents the position is 21st.
- Expected: **hold, provisional 21**.

## Table

| case_id | variant | expected_status | expected_value |
|---|---|---|---|
| PV-044 | V1 | certified | 9 |
| PV-017 | V1 | certified | 18 |
| PV-023 | V2 | certified | 9 |
| PV-027 | V2 | certified | 20 |
| PV-048 | V3 | provisional | 10 |
| PV-039 | V3 | provisional | 21 |
