# Closed-book note

Every rider, team, race, outlet and place name in this kit is assembled by `timeline.py`
from invented syllables (see the `FIRST_*`, `SUR_*`, `PLACE_*`, `TEAM_*` lists). Dates are
in 2031. None of it refers to real people or real events; any resemblance is coincidental.

Consequence: a model cannot answer a question from memory. Without the provided documents
there is nothing to recall, so the only routes to a correct answer are reading the ruling
ledger as of the cutoff (trap cases), copying a press value that nothing has superseded
(clean cases), or holding (unknowable cases).

`copy_baseline.py` measures the generator itself: copying the most recent press report
before the cutoff is right on every clean question and wrong on every trap question. If
that ever fails, the generator is broken, not the model.
