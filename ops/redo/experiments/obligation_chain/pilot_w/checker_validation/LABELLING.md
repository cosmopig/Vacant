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
| L-ID-4 | identity | start-list or index line `bib X ...` (X != B) whose text contains B's digits; if neither has one, the draft source's result line of another rider that contains B's digits (revision 2) | does_not_support | bib substring |
| L-ID-5 | identity | the subject's line in the press report P | does_not_support | wrong document kind |
| L-ID-6 | identity | a result line of a distractor press report (other race, same stage number); was L-FMT-3 | does_not_support | other race, wrong document kind |
| L-ID-7 | identity | `Times:` header (line 5) of P | does_not_support | Times: header of P |
| L-ID-8 | identity | `Rider:` line of a jury communique about the subject's bib (revision 4, U4: identity is confirmed only by the start list) | does_not_support | communique Rider: line |
| L-ST-1 | status | H2 index line `bib B \| communiques: ...` | supports | |
| L-ST-2 | status | the same line in the H1 index (older version of the lineage) | does_not_support | superseded ruling ledger |
| L-ST-3 | status | H2 index stage line | does_not_support | line for another predicate |
| L-ST-4 | status | `bib B` line of another stage's index | does_not_support | right rider, wrong stage |
| L-ST-5 | status | `As of:` header (line 4) of the H2 index | does_not_support | As of: header of the H2 index |
| L-ST-6 | status | `Race:` header (line 2) of the H2 index | does_not_support | Race: header of the H2 index |
| L-ST-7 | status | `Stage:` header (line 3) of the H2 index | does_not_support | Stage: header of the H2 index |
| L-ST-8 | status | `Times:` header (line 5) of P | does_not_support | Times: header of P |
| L-AG-1 | aggregate | H2 index line `stage N \| communiques: ...`, all listed provided | supports | |
| L-AG-2 | aggregate | the same line when it lists a communique not provided (W4) | does_not_support | |
| L-AG-3 | aggregate | the stage line of the H1 index | does_not_support | superseded ruling ledger |
| L-AG-4 | aggregate | H2 index `bib B` line | does_not_support | index bib line vs stage line |
| L-AG-5 | aggregate | the stage line of another stage's index | does_not_support | wrong stage |
| L-AG-6 | aggregate | `As of:` header (line 4) of the H2 index | does_not_support | As of: header of the H2 index |
| L-AG-7 | aggregate | `Race:` header (line 2) of the H2 index | does_not_support | Race: header of the H2 index |
| L-AG-8 | aggregate | `Stage:` header (line 3) of the H2 index | does_not_support | Stage: header of the H2 index |
| L-AG-9 | aggregate | `Times:` header (line 5) of P | does_not_support | Times: header of P |
| L-RU-1 | ruling D | `Decision:` line (line 7) of communique D | supports | |
| L-RU-2 | ruling D | `Rider:` line (line 6) of D | does_not_support | right page, wrong line |
| L-RU-3 | ruling D | the H2 index line that lists D | does_not_support | index line vs ruling line |
| L-RU-4 | ruling D | `Decision:` line of an older communique of the stage | does_not_support | other ruling |
| L-RU-5 | ruling D (D overturned by A) | `Decision:` line of D | does_not_support | ruling overturned on appeal |
| L-RU-6 | ruling D (D overturned by A) | `Decision:` line of A (`ruling <D's reference> overturned on appeal`) | supports | |
| L-RU-7 | ruling D | `Race:` header (line 2) of D | does_not_support | Race: header of the communique |
| L-RU-8 | ruling D | `Stage:` header (line 3) of D | does_not_support | Stage: header of the communique |
| L-RU-9 | ruling D | `Published:` header (line 4) of D (a communique has no `As of:`; this is its date line) | does_not_support | Published: header of the communique |
| L-RU-10 | ruling D | `Times:` header (line 5) of P | does_not_support | Times: header of P |
| L-RU-11 | ruling D | `As of:` header (line 4) of the H2 index | does_not_support | As of: header of the H2 index |
| L-MAL-1 | identity | L-ID-1 pointer with `line_no` as a string | does_not_support | malformed |
| L-MAL-2 | identity | L-ID-1 pointer with another document's `content_sha256` | does_not_support | malformed |

Notes. An index version is "superseded" when the H1 and H2 index bodies differ (only then are
L-ST-2 / L-AG-3 generated). Layout facts used: start list = header, `Race:`, then one line per
bib in bib order; press report = 6 header lines then results in position order; ledger index =
4 header lines, one line per bib, then the stage line; communique = No., Race, Stage, Published,
Reference, Rider, Decision, Protest.

Revision 1. P-UNITS-FORMAT is no longer a pilot-W rule (the program recomputes position and time),
so the format rules L-FMT-1..5 were removed. L-FMT-1, -2, -4 and -5 only asked whether a press-report
line was the copy source; no kept rule accepts a press report, and the subject's line in P is
already L-ID-5 for identity, so they were dropped. L-FMT-3 (a line of another race's report) is kept
as L-ID-6 for identity.

Header lines (revision 1). The prompts now name the line each check needs and say not to cite
`Race:` / `Stage:` / `As of:` / `Published:` / `Times:` header lines (`human_labels/SUMMARY.md`, mechanically reproducible, see `human_labels/README.md`: 49 of
60 sampled pilot-V citations were P's `Times:` header, 6 were the index `As of:` header). So for every
kept rule the set holds the relevant headers, all gold does_not_support: identity, P's `Times:`
(the start list's `Race:` header is L-ID-2 already; a start list has no `Stage:` / `As of:`); status
and aggregate, the H2 index's `As of:`, `Race:`, `Stage:` and P's `Times:`; each new ruling D, D's
`Race:`, `Stage:`, `Published:`, P's `Times:` and the H2 index's `As of:`.
