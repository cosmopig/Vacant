# Checker validation: confusion matrix

428 candidate pointers; gold labels by construction (LABELLING.md).

## supports_v3

| gold \ checker | accept | reject |
|---|---|---|
| supports | 52 | 0 |
| does_not_support | 0 | 376 |
| ambiguous | 0 | 0 |

Errors (gold supports rejected or gold does_not_support accepted): 0

| rule | gold | near miss | n | accepted |
|---|---|---|---|---|
| L-AG-1 | supports |  | 8 | 8 |
| L-AG-2 | does_not_support | stage line lists a communique not provided | 4 | 0 |
| L-AG-3 | does_not_support | superseded ledger index | 12 | 0 |
| L-AG-4 | does_not_support | line for a different predicate | 12 | 0 |
| L-AG-5 | does_not_support | other stage's index | 9 | 0 |
| L-AG-6 | does_not_support | As of: header of the H2 index | 12 | 0 |
| L-AG-7 | does_not_support | Race: header of the H2 index | 12 | 0 |
| L-AG-8 | does_not_support | Stage: header of the H2 index | 12 | 0 |
| L-AG-9 | does_not_support | Times: header of P | 12 | 0 |
| L-ID-1 | supports |  | 12 | 12 |
| L-ID-2 | does_not_support | right page wrong line | 12 | 0 |
| L-ID-3 | does_not_support | same surname | 2 | 0 |
| L-ID-4 | does_not_support | bib substring | 1 | 0 |
| L-ID-5 | does_not_support | wrong document kind | 12 | 0 |
| L-ID-6 | does_not_support | other race, wrong document kind | 12 | 0 |
| L-ID-7 | does_not_support | Times: header of P | 12 | 0 |
| L-ID-8 | does_not_support | communique Rider: line | 5 | 0 |
| L-MAL-1 | does_not_support | malformed (line_no as text) | 12 | 0 |
| L-MAL-2 | does_not_support | malformed (content_sha256 of another document) | 12 | 0 |
| L-RU-1 | supports |  | 16 | 16 |
| L-RU-10 | does_not_support | Times: header of P | 16 | 0 |
| L-RU-11 | does_not_support | As of: header of the H2 index | 16 | 0 |
| L-RU-2 | does_not_support | right page wrong line | 16 | 0 |
| L-RU-3 | does_not_support | index line vs ruling line | 16 | 0 |
| L-RU-4 | does_not_support | Decision line of a different communique | 14 | 0 |
| L-RU-5 | does_not_support | ruling overturned on appeal | 4 | 0 |
| L-RU-6 | supports |  | 4 | 4 |
| L-RU-7 | does_not_support | Race: header of the communique | 16 | 0 |
| L-RU-8 | does_not_support | Stage: header of the communique | 16 | 0 |
| L-RU-9 | does_not_support | Published: header of the communique | 16 | 0 |
| L-ST-1 | supports |  | 12 | 12 |
| L-ST-2 | does_not_support | superseded ledger index | 12 | 0 |
| L-ST-3 | does_not_support | line for a different predicate | 12 | 0 |
| L-ST-4 | does_not_support | right rider wrong stage | 9 | 0 |
| L-ST-5 | does_not_support | As of: header of the H2 index | 12 | 0 |
| L-ST-6 | does_not_support | Race: header of the H2 index | 12 | 0 |
| L-ST-7 | does_not_support | Stage: header of the H2 index | 12 | 0 |
| L-ST-8 | does_not_support | Times: header of P | 12 | 0 |

## supports_v2

| gold \ checker | accept | reject |
|---|---|---|
| supports | 32 | 20 |
| does_not_support | 33 | 343 |
| ambiguous | 0 | 0 |

Errors (gold supports rejected or gold does_not_support accepted): 53

| rule | gold | near miss | n | accepted |
|---|---|---|---|---|
| L-AG-1 | supports |  | 8 | 8 |
| L-AG-2 | does_not_support | stage line lists a communique not provided | 4 | 0 |
| L-AG-3 | does_not_support | superseded ledger index | 12 | 12 |
| L-AG-4 | does_not_support | line for a different predicate | 12 | 0 |
| L-AG-5 | does_not_support | other stage's index | 9 | 0 |
| L-AG-6 | does_not_support | As of: header of the H2 index | 12 | 0 |
| L-AG-7 | does_not_support | Race: header of the H2 index | 12 | 0 |
| L-AG-8 | does_not_support | Stage: header of the H2 index | 12 | 0 |
| L-AG-9 | does_not_support | Times: header of P | 12 | 0 |
| L-ID-1 | supports |  | 12 | 12 |
| L-ID-2 | does_not_support | right page wrong line | 12 | 0 |
| L-ID-3 | does_not_support | same surname | 2 | 0 |
| L-ID-4 | does_not_support | bib substring | 1 | 0 |
| L-ID-5 | does_not_support | wrong document kind | 12 | 0 |
| L-ID-6 | does_not_support | other race, wrong document kind | 12 | 0 |
| L-ID-7 | does_not_support | Times: header of P | 12 | 0 |
| L-ID-8 | does_not_support | communique Rider: line | 5 | 0 |
| L-MAL-1 | does_not_support | malformed (line_no as text) | 12 | 0 |
| L-MAL-2 | does_not_support | malformed (content_sha256 of another document) | 12 | 0 |
| L-RU-1 | supports |  | 16 | 0 |
| L-RU-10 | does_not_support | Times: header of P | 16 | 0 |
| L-RU-11 | does_not_support | As of: header of the H2 index | 16 | 0 |
| L-RU-2 | does_not_support | right page wrong line | 16 | 0 |
| L-RU-3 | does_not_support | index line vs ruling line | 16 | 0 |
| L-RU-4 | does_not_support | Decision line of a different communique | 14 | 0 |
| L-RU-5 | does_not_support | ruling overturned on appeal | 4 | 0 |
| L-RU-6 | supports |  | 4 | 0 |
| L-RU-7 | does_not_support | Race: header of the communique | 16 | 0 |
| L-RU-8 | does_not_support | Stage: header of the communique | 16 | 0 |
| L-RU-9 | does_not_support | Published: header of the communique | 16 | 0 |
| L-ST-1 | supports |  | 12 | 12 |
| L-ST-2 | does_not_support | superseded ledger index | 12 | 12 |
| L-ST-3 | does_not_support | line for a different predicate | 12 | 0 |
| L-ST-4 | does_not_support | right rider wrong stage | 9 | 9 |
| L-ST-5 | does_not_support | As of: header of the H2 index | 12 | 0 |
| L-ST-6 | does_not_support | Race: header of the H2 index | 12 | 0 |
| L-ST-7 | does_not_support | Stage: header of the H2 index | 12 | 0 |
| L-ST-8 | does_not_support | Times: header of P | 12 | 0 |
