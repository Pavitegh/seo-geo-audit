# Scoring

Implemented in `scripts/score.py`. Keep this file and that docstring in agreement.

## Pillars from checks: SEO, AEO, GEO, Presence

Each check has a severity weight: critical 10, high 6, medium 3, low 1, info 0.

- pass earns the full weight, warn earns half, fail earns nothing
- `unknown` (not measured), `na` (doesn't apply) and `info` are left out entirely

Pillar score = earned ÷ possible × 100. A measurement gap can't raise or lower a score,
which is why unmeasured items are listed separately in the report.

## AI visibility (measured)

- Unbranded questions (discovery, problem) are **70%**. Each answer scores 1 if
  it names the business in the top 3 or in an answer without a list, 0.6 if lower in a list,
  and 0 if it doesn't name the business.
- Branded questions (comparison, brand, facts) are **30%**. A comparison names the business, so
  being mentioned there proves nothing; it's judged on accuracy and on whether the answer favours them. Each answer scores 1 if the engine knows the
  business and its facts are correct, 0.5 if partly wrong, and 0 if wrong or unknown.
  Before `ai_review.json` is filled in, a known business scores 0.7.
- Per-engine scores use the same formula on that engine's answers.
- Share of voice = the business's unbranded mentions ÷ (its mentions + every competitor
  mention recorded in `ai_review.json`).

## Overall

| Pillar | Weight |
|---|---|
| Search (SEO) | 25 |
| Answers (AEO) | 15 |
| AI readiness (GEO) | 20 |
| Off-site presence | 20 |
| AI visibility | 20 |

- No website: SEO, AEO and GEO count as 0. A business without a site is genuinely hard
  for engines to recommend, and a flattering score would hide the main finding.
- A pillar that wasn't measured (for example, presence skipped) is left out, the rest are
  re-weighted, and the report labels the score partial.

Grades: A 90+ (Excellent), B 75–89 (Good), C 60–74 (Needs work), D 40–59 (Poor),
F under 40 (Critical).
