# Checker validation: confusion matrix

329 candidate pointers; gold labels by construction (LABELLING.md).

## supports_v3

| gold \ checker | accept | reject |
|---|---|---|
| supports | 61 | 0 |
| does_not_support | 0 | 217 |
| ambiguous | 0 | 51 |

Errors (gold supports rejected or gold does_not_support accepted): 0

| rule | gold | near miss | n | accepted |
|---|---|---|---|---|
| L-AG-1 | supports |  | 9 | 9 |
| L-AG-2 | does_not_support | stage line lists a communique not provided | 3 | 0 |
| L-AG-3 | does_not_support | superseded ledger index | 12 | 0 |
| L-AG-4 | does_not_support | line for a different predicate | 12 | 0 |
| L-AG-5 | does_not_support | other stage's index | 7 | 0 |
| L-FMT-1 | supports |  | 12 | 12 |
| L-FMT-2 | does_not_support | right page wrong line | 12 | 0 |
| L-FMT-3 | does_not_support | other race, same stage number, near name | 24 | 0 |
| L-FMT-4 | ambiguous | other outlet, same stage | 51 | 0 |
| L-FMT-5 | does_not_support | other outlet, same stage | 29 | 0 |
| L-ID-1 | supports |  | 12 | 12 |
| L-ID-2 | does_not_support | right page wrong line | 12 | 0 |
| L-ID-3 | does_not_support | same surname | 1 | 0 |
| L-ID-4 | does_not_support | bib substring | 3 | 0 |
| L-ID-5 | does_not_support | wrong document kind | 12 | 0 |
| L-MAL-1 | does_not_support | malformed (line_no as text) | 12 | 0 |
| L-MAL-2 | does_not_support | malformed (content_sha256 of another document) | 12 | 0 |
| L-RU-1 | supports |  | 10 | 10 |
| L-RU-2 | does_not_support | right page wrong line | 10 | 0 |
| L-RU-3 | does_not_support | index line vs ruling line | 10 | 0 |
| L-RU-4 | does_not_support | Decision line of a different communique | 9 | 0 |
| L-RU-5 | does_not_support | ruling overturned on appeal | 6 | 0 |
| L-RU-6 | supports |  | 6 | 6 |
| L-ST-1 | supports |  | 12 | 12 |
| L-ST-2 | does_not_support | superseded ledger index | 12 | 0 |
| L-ST-3 | does_not_support | line for a different predicate | 12 | 0 |
| L-ST-4 | does_not_support | right rider wrong stage | 7 | 0 |

## supports_v2

| gold \ checker | accept | reject |
|---|---|---|
| supports | 45 | 16 |
| does_not_support | 30 | 187 |
| ambiguous | 0 | 51 |

Errors (gold supports rejected or gold does_not_support accepted): 46

| rule | gold | near miss | n | accepted |
|---|---|---|---|---|
| L-AG-1 | supports |  | 9 | 9 |
| L-AG-2 | does_not_support | stage line lists a communique not provided | 3 | 0 |
| L-AG-3 | does_not_support | superseded ledger index | 12 | 12 |
| L-AG-4 | does_not_support | line for a different predicate | 12 | 0 |
| L-AG-5 | does_not_support | other stage's index | 7 | 0 |
| L-FMT-1 | supports |  | 12 | 12 |
| L-FMT-2 | does_not_support | right page wrong line | 12 | 0 |
| L-FMT-3 | does_not_support | other race, same stage number, near name | 24 | 0 |
| L-FMT-4 | ambiguous | other outlet, same stage | 51 | 0 |
| L-FMT-5 | does_not_support | other outlet, same stage | 29 | 0 |
| L-ID-1 | supports |  | 12 | 12 |
| L-ID-2 | does_not_support | right page wrong line | 12 | 0 |
| L-ID-3 | does_not_support | same surname | 1 | 0 |
| L-ID-4 | does_not_support | bib substring | 3 | 0 |
| L-ID-5 | does_not_support | wrong document kind | 12 | 0 |
| L-MAL-1 | does_not_support | malformed (line_no as text) | 12 | 0 |
| L-MAL-2 | does_not_support | malformed (content_sha256 of another document) | 12 | 0 |
| L-RU-1 | supports |  | 10 | 0 |
| L-RU-2 | does_not_support | right page wrong line | 10 | 0 |
| L-RU-3 | does_not_support | index line vs ruling line | 10 | 0 |
| L-RU-4 | does_not_support | Decision line of a different communique | 9 | 0 |
| L-RU-5 | does_not_support | ruling overturned on appeal | 6 | 0 |
| L-RU-6 | supports |  | 6 | 0 |
| L-ST-1 | supports |  | 12 | 12 |
| L-ST-2 | does_not_support | superseded ledger index | 12 | 12 |
| L-ST-3 | does_not_support | line for a different predicate | 12 | 0 |
| L-ST-4 | does_not_support | right rider wrong stage | 7 | 6 |
