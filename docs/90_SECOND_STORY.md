# The 90-second story

The spoken version of this study, for an interview or a hallway. About 250 words,
which is 90 seconds at a normal speaking pace. Its exact figures are pinned to the
results files by `tests/test_report_consistency.py`.

---

Product teams keep concluding that a feature drives engagement because the
people who use it are more engaged. But nobody assigned anyone to that feature.
Users chose it, and the ones who choose are already the engaged ones. That is
endogeneity: the treatment is decided inside the same system as the outcome.

I wanted to know two things. How wrong is the naive number, and when the
standard correction fails, does anything warn you?

Real data has no answer key, so I started with simulated data where I planted
the true effect, including conditions built to break the method. When the
confounder is measured, matching gets close to the truth. When one is missing,
the estimate nearly doubles and its 95% interval holds the truth only 7% of the
time, while looking about as confident.

Then I ran the pre-registered specification on about 50,000 MovieLens users. The naive
gap was 109 extra ratings; matching brought it to 97. Six of the seven balance checks
passed and one just missed. Then a pre-treatment variable I had deliberately left out of
the match came back almost three times as high for the treated group, and a placebo date
found an effect where none can exist. So 97, with the heaviest 1% capped, is best read as
an upper bound, not an effect.

The lesson: a corrected number can still be confounded, the balance table may not
tell you, and the cheap check that does is a negative control.

---

## If they ask a follow-up

**"So what is the real effect?"** On the capped count, most likely smaller than 97
ratings. The design cannot say by how much, or guarantee it is above zero. Saying that plainly is the
result, not a failure to get one.

**"Why not difference-in-differences?"** It was pre-registered as the
cross-check, with a rule for abandoning it. Pre-treatment trends differed
decisively (chi-squared 760.37 on 3 degrees of freedom), so the rule fired and
no DiD estimate is reported as causal.

**"What would you do with this at a company?"** Three things, in order: measure
from the adoption date, not signup; add a negative control to every matched
analysis; and simulate the team's own setup before trusting an interval.

**"What did you get wrong?"** An audit four months later found the bootstrap did
not follow the registered procedure, the negative control used a different SMD
scale from the balance table, and two README claims overreached. Four days later I found
the bigger one: the propensity model's solver had stopped just short of its solution.
Solved fully, the estimate went from 99.09 to 97.26 and one balance check went from a pass
to a narrow miss. A sign of it had been in my own limitations file: a lopsided interval that
I had written down instead of tracing. Every correction is logged in PREREGISTRATION.md
section 14.
