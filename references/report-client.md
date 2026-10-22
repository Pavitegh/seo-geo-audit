# Writing the client brief (narrative.json)

The client gets `report.pdf`: a short brief of about 7 pages, branded from
`config/brand.json`. You keep `report.md`, the full technical record. The brief doesn't sell:
no prices, no packages, no call to action, just contact details on the back page. The
analysis is the pitch. If a business owner reads it and thinks "I didn't know that, and I
need someone who does", it has worked.

`brief.py` lays out the pages from the data. `narrative.json` supplies the judgement. Every
field has an automatic fallback, but the fallbacks read generic, so write all of them for
any brief a client will see.

## The pages

| Page | Built from | Job |
|---|---|---|
| Cover | `cover_stat` or the AI numbers | One number that stops them, e.g. "0/15 times AI recommended you" |
| The short version | `headline`, `key_points`, scores | Everything that matters, readable in 30 seconds |
| What your customers hear | `featured_answers` | Real AI answers as chat conversations, competitors highlighted |
| Who AI recommends instead | AI results, review errors | The ranking they're losing, and what AI gets wrong about them |
| Why it's happening | `root_causes`, `strengths` | Causes with evidence; credit for what works |
| Where to focus | first 5 `top_actions` | What would move the needle, impact against effort |
| Back | method stats, `closing_quote`, brand | How it was measured, the line they'll remember, contact |

## Voice

- **Sharp.** Short sentences. Lead with the fact, then the meaning. "AI never recommends
  Smile Dental", not "There may be some opportunities to improve AI visibility".
- **Specific.** Names, numbers and quotes: the competitor AI named, the review count it got
  wrong, the address that doesn't exist any more. Specifics prove the work was real.
- **Their words, not ours.** The reader runs a clinic or a shop, not a website. Describe
  what a problem *does* to them, never the technology behind it. The technical report keeps
  the jargon. Common swaps:

  | Instead of | Write |
  |---|---|
  | JavaScript, rendering | "parts of the site are invisible to Google and AI" |
  | crawl, crawler, bot | "read", "Google and AI assistants" |
  | schema, structured data, JSON-LD | "business details written for Google and AI", "a behind-the-scenes summary" |
  | NAP | "name, address and phone" |
  | robots.txt, sitemap, canonical, noindex | describe the effect: "Google is told not to read these pages" |
  | domain, parked | "web address", "no longer works" |
  | indexed | "shows up on Google" |
  | SEO / AEO / GEO | "found on Google", "answers customers' questions", "recommended by AI" |
  | headings, H1, meta description | "questions written the way customers ask them", "the summary under your link on Google" |

  `report.py` runs a plain-language check on every brief and lists any technical term it
  finds outside the quoted AI answers (those stay verbatim). Fix every one in
  `narrative.json` before the brief goes out.
- **Honest.** Every claim must be traceable to an answer file, a listing or a check. If AI
  got something right, say so. Don't inflate. One true surprising fact beats five vague
  alarms.
- **No selling.** No "we can fix this", no "contact us to get started". The "Where to focus"
  page says *what* would change things, never *who* should do it or how much it costs.

## Fields

```json
{
  "headline": "Patients rate you 4.8★. AI recommends your competitors.",
  "key_points": [
    {"title": "AI never recommends Smile Dental.", "detail": "0 of 15 answers... named instead."},
    {"title": "When AI does talk about you, it gets you wrong.", "detail": "..."},
    {"title": "Your best asset is split three ways.", "detail": "..."}
  ],
  "cover_stat": {"value": "0/15", "caption": "times ChatGPT, Gemini and Claude recommended ..."},
  "featured_answers": [
    {"engine": "chatgpt", "qid": "q1"},
    {"engine": "gemini", "qid": "q6", "note": "One line on why this answer matters or what's true."}
  ],
  "root_causes": [{"title": "Three Google profiles that don't look like one business", "evidence": "..."}],
  "strengths": ["..."],
  "top_actions": [{"title": "...", "why": "...", "impact": "high|medium|low", "effort": "low|medium|high",
                   "owner": "site-fix|setup|content", "finding_ids": ["PRES-01"]}],
  "closing_quote": {"engine": "gemini", "qid": "q6", "text": "Exact words from the answer file"},
  "summary": ["Longer paragraphs, used in report.md only."],
  "roadmap": {"30": [], "60": [], "90": []}
}
```

- **headline**: 12 words or fewer, a contrast or a surprise. It's the title of page 2.
- **key_points**: exactly three. Title ≤ 8 words, written as a finding; detail is one or two
  sentences of proof.
- **cover_stat**: leave it out to use "named in X of Y recommendation answers". Override it
  when another number lands harder, such as a wrong review count or a competitor's lead.
  Use the "N/M" form for the big two-tone number.
- **featured_answers**: three. Pick for impact: the plainest miss on the biggest question,
  the miss with the clearest cause (e.g. competitors cited through pages the client lacks),
  and the worst wrong answer. Include a win if there is one, because it builds trust.
  `note` is what the reader should take away; if you leave it out, the review's errors are
  shown. The quoted text is the review `excerpt`, so pick excerpts that name names.
- **root_causes**: three to five. Each title names a cause, not a symptom; evidence is the
  specific fact behind it.
- **top_actions**: up to ten for `report.md`; the brief shows the first five, so order them
  by what moves AI answers soonest for the least effort. Titles say *what* changes ("Make
  the Google profiles match"), never *who* does it.
- **closing_quote**: the single AI sentence the owner will repeat to a colleague, quoted
  exactly (you may trim the start or end, but don't change words). Usually the most
  damaging wrong answer, or a competitor being recommended in their place.

## Before you send

Open the PDF pages as images and check: the cover number reads instantly, three chat cards
fit on their page, nothing important is split across pages, and every name and number
matches the answer files.
