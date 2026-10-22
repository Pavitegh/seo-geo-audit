# Writing the client report (narrative.json)

`report.py` lays out the PDF from the data. The narrative supplies the judgement: what
matters most for *this* business, in words the owner understands. Without it the report
falls back to a generic ranking, which reads like a machine wrote it. Write it for every
audit a client will see.

## Who reads it

A business owner, not a marketer. They want to know: Am I being found? Why not? What do I
do first? What will it cost me in time or money? Write for that person.

- Plain words. "Google can't read your opening hours", not "LocalBusiness schema lacks
  openingHoursSpecification". The technical report keeps the jargon.
- Lead with what AI and customers actually see. "When we asked ChatGPT for the best dentist
  in Surrey, it named three competitors and not you" is the sentence that gets a reaction.
- Specific beats general. Name the competitor, quote the wrong fact, give the number.
- Honest. Don't inflate problems or promise rankings. AI answers vary; say so once and move on.
- No fear-mongering and no hype ("dominate AI!").

## Schema

```json
{
  "headline": "One sentence verdict, max ~25 words. Shown on the cover and the summary.",
  "summary": [
    "2-3 short paragraphs. First: where they stand and the single biggest reason.",
    "Second: what AI says about them, with one concrete example.",
    "Third (optional): the opportunity: what changes if they act."
  ],
  "strengths": ["3-4 genuine things going well, plain words"],
  "ai_takeaway": "Two sentences that open the 'What AI says about you' page.",
  "top_actions": [
    {"title": "Short imperative, plain words (max ~12 words)",
     "why": "One sentence: the result for the business, not the mechanism",
     "impact": "high|medium|low", "effort": "low|medium|high",
     "owner": "site-fix|setup|content", "finding_ids": ["GEO-01", "SEO-L2"]}
  ],
  "roadmap": {"30": ["..."], "60": ["..."], "90": ["..."]},
  "notes_for_owner": "Optional closing line, e.g. what you need from them to start."
}
```

## Choosing the top actions

Up to 10, ordered by what moves the needle soonest for the least effort. Group related
findings into one action (schema + sameAs + consistent name → "Add business details in the
format Google and AI read"). Typical order of value for a local business:

1. Anything blocking visibility outright: noindex, AI/search bots blocked, firewall
   blocking, content invisible without JavaScript, not indexed in Bing/Google.
2. Google Business Profile completeness, and NAP consistency across listings.
3. Wrong facts in AI answers: fix the source the AI used.
4. Reviews: volume and recency against the competitors AI names.
5. LocalBusiness/Organization schema with sameAs.
6. Service pages with direct answers and FAQs.
7. Third-party mentions: local roundups, press, community.

The roadmap puts quick technical fixes and listings in the first 30 days, content and
schema in 31–60, and reviews, mentions and new pages in 61–90.
