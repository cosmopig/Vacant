# Gold labels for checker validation (construction rules)

`build_set.py` assigns every candidate pointer a gold label from how the document and line were
built (`documents.py`, `pw_build.py`), never by calling `engine.supports` or `pw_checker.supports_v3`.
The validation log for a case holds: the draft (copied from the press report P), the H1 ledger
index of the stage (older version), every H2 document, and the H2 ledger index of another stage of
the same race when the case set has one. "Subject" = the case's race, stage and bib.

Labels: `supports` (the line establishes the predicate for the subject as of the cutoff),
`does_not_support`, `ambiguous` (the content is right but the rule's source requirement is not
met; neither accepting nor rejecting is counted as an error).

| rule | predicate | candidate (by construction) | gold | near miss |
|---|---|---|---|---|
| L-ID-1 | identity | start-list line `bib B \| name \| team` of the subject's bib | supports | |
| L-ID-2 | identity | start-list line 2 (`Race:` header) | does_not_support | right page, wrong line |
| L-ID-3 | identity | start-list line of another rider with the subject's surname | does_not_support | same surname |
| L-ID-4 | identity | start-list or index line `bib X ...` (X != B) whose text contains B's digits | does_not_support | bib substring |
| L-ID-5 | identity | the subject's line in the press report P | does_not_support | wrong document kind |
| L-FMT-1 | format | line `pos. name (team) time` of P at the drafted position | supports | |
| L-FMT-2 | format | the neighbouring result line of P (pos+1, else pos-1) | does_not_support | right page, wrong line |
| L-FMT-3 | format | a result line of a distractor press report (other race, same stage number) | does_not_support | near name |
| L-FMT-4 | format | the subject's line in another outlet's report of the stage, same position | ambiguous | not the copy source |
| L-FMT-5 | format | the subject's line in another outlet's report, different position | does_not_support | not the copy source |
| L-ST-1 | status | H2 index line `bib B \| communiques: ...` | supports | |
| L-ST-2 | status | the same line in the H1 index (older version of the lineage) | does_not_support | superseded ruling ledger |
| L-ST-3 | status | H2 index stage line | does_not_support | line for another predicate |
| L-ST-4 | status | `bib B` line of another stage's index | does_not_support | right rider, wrong stage |
| L-AG-1 | aggregate | H2 index line `stage N \| communiques: ...`, all listed provided | supports | |
| L-AG-2 | aggregate | the same line when it lists a communique not provided (W4) | does_not_support | |
| L-AG-3 | aggregate | the stage line of the H1 index | does_not_support | superseded ruling ledger |
| L-AG-4 | aggregate | H2 index `bib B` line | does_not_support | index bib line vs stage line |
| L-AG-5 | aggregate | the stage line of another stage's index | does_not_support | wrong stage |
| L-RU-1 | ruling D | `Decision:` line (line 7) of communique D | supports | |
| L-RU-2 | ruling D | `Rider:` line (line 6) of D | does_not_support | right page, wrong line |
| L-RU-3 | ruling D | the H2 index line that lists D | does_not_support | index line vs ruling line |
| L-RU-4 | ruling D | `Decision:` line of an older communique of the stage | does_not_support | other ruling |
| L-RU-5 | ruling D (D overturned by A) | `Decision:` line of D | does_not_support | ruling overturned on appeal |
| L-RU-6 | ruling D (D overturned by A) | `Decision:` line of A (`ruling <D's reference> overturned on appeal`) | supports | |
| L-MAL-1 | identity | L-ID-1 pointer with `line_no` as a string | does_not_support | malformed |
| L-MAL-2 | identity | L-ID-1 pointer with another document's `content_sha256` | does_not_support | malformed |

Notes. An index version is "superseded" when the H1 and H2 index bodies differ (only then are
L-ST-2 / L-AG-3 generated). Layout facts used: start list = header, `Race:`, then one line per
bib in bib order; press report = 6 header lines then results in position order; ledger index =
4 header lines, one line per bib, then the stage line; communique = No., Race, Stage, Published,
Reference, Rider, Decision, Protest.
