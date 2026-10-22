---
name: seo-geo-audit
description: Audits how visible a business is in Google (SEO), answer boxes (AEO) and AI assistants like ChatGPT, Gemini and Claude (GEO), with or without a website. Crawls the site as search and AI crawlers see it, checks the Google Business Profile, listings and reviews, asks ChatGPT, Gemini and Claude real customer questions in the user's Chrome, and records who gets recommended. Produces a scored technical report, a client PDF quoting the AI answers, and findings.json for follow-up fix and setup skills. Use whenever the user wants an SEO, AEO, GEO, AI-search or local-search audit, report or score for a website, client, prospect or local business; asks why ChatGPT or Google doesn't recommend a business, whether AI can see a site, or what AI says about a business; or wants an audit PDF to win or onboard a client, even without the word "audit". Not for fixing the site or setting up accounts after the audit; those are separate skills.
---

# SEO / AEO / GEO audit

The goal is a report a business owner believes and acts on: where they stand in Google and
in AI answers, why, and the few things to do first. The proof is the "What AI says about
you" page: real questions, real answers, and the competitors that got named instead.

## Two rules that shape everything

**Measure, don't guess.** Every score comes from a check with evidence or an answer saved
verbatim. Anything not measured is shown as "not checked", never as a pass. The client may
compare this report with what they see themselves, so it has to hold up.

**Scripts for facts, Claude for judgement.** Crawling, parsing, rule checks, scoring and the
PDF layout are scripts, so they're fast and repeatable. Choosing the questions, reading AI
answers for accuracy, judging listings and writing the narrative take judgement and stay
with you.

| Work | Who does it |
|---|---|
| Crawl, extract, speed, checks, mentions, score, report | scripts in `scripts/`, run as plain commands |
| Listings, reviews, mentions, index checks | you, in Claude in Chrome or WebSearch |
| Asking ChatGPT, Gemini, Claude | you, in Claude in Chrome (user's logins) |
| Reviewing answers, the narrative, the chat summary | you |

## Where things go

Scripts live in this skill's `scripts/` folder. They use only Python's standard library and
an installed Google Chrome or Chromium (found automatically; set `CHROME_PATH` to point at
another one). Output goes in the current project, never inside the skill:

```
<project>/audits/<business-slug>/<YYYY-MM-DD>/
  business.json      intake: who the business is (you write it)
  crawl.json         site-level facts            (crawl.py)
  pages.json         per-page facts              (crawl.py, extract.py)
  pages/ rendered/   raw HTML and JS-rendered HTML of key pages
  speed.json         Core Web Vitals             (speed.py)
  presence.json      listings, reviews, mentions (you)
  queries.json       the questions asked         (you)
  ai_answers/        <engine>/<qid>.md, verbatim (you)
  ai_mentions.json   who was named, cited        (mentions.py)
  ai_review.json     accuracy, competitors, quotes (mentions.py creates, you fill)
  findings.json      every check, the contract for the fix and setup skills (checks.py)
  scores.json        pillar and overall scores   (score.py)
  narrative.json     plain-English layer         (you)
  report.md          technical report            (report.py)
  report.pdf         client brief, branded       (report.py + brief.py)
```

A dated folder per run means a re-audit can sit next to the first one.

The crawl and speed scripts need network access. If a script fails with "nodename nor
servname" or similar DNS errors on a site that opens fine in the browser, the command
sandbox is blocking the network; rerun it with the sandbox disabled.

## Workflow

### 0. Brand (first run only)

If `config/brand.json` doesn't exist in the skill folder, ask the user for the agency name,
a one-line "about", website, email, phone, an optional logo file and the two brand colours
(`ink`, `accent`). Write it from `config/brand.example.json`; the logo goes in `config/`
too. Every client brief uses it, and the back page shows the contact details. If they're
empty, tell the user before sending a brief. The file is git-ignored, so it stays local.

### 1. Intake → business.json

Get the website (or confirm there isn't one), business name, city/area, and main services.
Read the homepage before asking anything. Most facts are on it, and the user shouldn't have
to type what you can read. Ask only for real gaps. Then write:

```json
{
  "name": "Smile Dental Surrey",
  "aliases": ["Smile Dental"],
  "website": "https://smiledentalsurrey.ca",
  "type": "local",
  "category": "Dentist",
  "city": "Surrey", "region": "BC", "country": "CA",
  "address": "123 King George Blvd, Surrey, BC V3T 2W1",
  "phone": "604-555-0100",
  "locations": [
    {"label": "King George", "address": "123 King George Blvd, Surrey, BC V3T 2W1", "phone": "604-555-0100"}
  ],
  "services": ["family dentistry", "emergency dentist", "teeth whitening", "invisalign"],
  "ideal_customer": "Families in North Surrey",
  "notes": ""
}
```

- `type`: `local` (serves a place), `online` (no place matters) or `both`. Local-only
  checks (NAP, LocalBusiness schema, Business Profile) switch off for `online`.
- `aliases`: the other names people and AI really use (shortened, with or without
  "Inc", the old name). Mention detection depends on it, so include variants.
- `locations`: one entry per branch for a multi-location business. The NAP checks accept
  any listed address or phone, so a branch's own number isn't flagged as a mismatch.
  Leave it out for a single location.
- `website`: null when there's none. That turns on the no-website path
  (`references/presence.md`, last section).

### 2. Crawl and check the site (website path)

```bash
python3 scripts/crawl.py <url> --out <dir>          # ~1-3 min; --max-pages 50 default
python3 scripts/speed.py <dir>                      # ~1-3 min
python3 scripts/checks.py <dir>                     # instant; rerun after each later step
```

Read the printed FAIL lines and the bot summary. Two things deserve a closer look before you
move on, because they change the story:
- **GEO-04 (content without JavaScript)**: if it fails, open `rendered/` next to `pages/` for
  that page to confirm what's missing. A site that's blank to AI crawlers is the headline.
- **GEO-01/GEO-03 (AI bots)**: a blocked OAI-SearchBot or a firewall refusing AI bots
  explains AI invisibility on its own. `references/ai-crawlers.md` has what each bot controls.

`speed.py` needs `PAGESPEED_API_KEY` in the environment for reliable results (it's free:
Google Cloud console → enable PageSpeed Insights API → create key). Google's keyless quota is
shared worldwide and often used up. Without a key the speed check shows "not checked"; tell
the user once how to add a key, and don't block the audit on it.

### 3. Off-site presence → presence.json

Follow `references/presence.md`. This is the main work when there's no website. Then rerun
`checks.py`.

### 4. The AI question set → queries.json

Follow `references/llm-queries.md` §1. Eight questions by default, with the city in every
unbranded one. Show them to the user once and continue unless they change them.

### 5. Ask the engines → ai_answers/, ai_review.json

Follow `references/llm-queries.md` §2–4: a fresh temporary/incognito chat per question, web
search on, only the answer saved (never the page around it), then
`python3 scripts/mentions.py <dir>`, then read each answer and fill `ai_review.json`.
Expect about 25 minutes for 24 answers; Gemini is the slow one. Tell the user it's running
and that it uses their own signed-in Chrome.

The answers are where the best findings come from, so read them as an investigator, not
just a scorer. In the first real audits they turned up a parked email domain, a second
Google profile for the same shop under another name, a website giving two postal codes for
one clinic, and Gemini steering patients to a competitor for services the client offers.
When an answer surprises you, check the client's own pages and listings before calling it
an AI error.

### 6. Score

```bash
python3 scripts/checks.py <dir>
python3 scripts/score.py <dir>
```

### 7. Narrative and report

The client gets a short branded brief, not the technical report: about 7 pages that let the
findings do the persuading, with no prices, pitch or call to action. Write `narrative.json`
following `references/report-client.md` (headline, three key points, featured AI answers,
root causes, priorities, closing quote), then:

```bash
python3 scripts/report.py <dir>
```

`report.py` ends with a plain-language check of the client brief. Rewrite every term it
lists in `narrative.json` and run it again until it reports none: the brief is read by
business owners, and one stray "JavaScript" or "structured data" makes it feel like it
wasn't written for them.

Look at the PDF before handing it over:
`python3 scripts/pdf_pages.py <dir>/report.pdf <scratch dir>` turns each page into an image to
read. Check that the cover number reads instantly, the three chat cards fit on their page,
nothing is split between pages, and every name and number matches the answer files.
Then open it for the user (`open <dir>/report.pdf`, or send the file).

### 8. Tell the user

In chat: the overall score and grade, the AI result in one line ("named in 2 of 18
recommendation answers; ChatGPT and Claude recommended Bright Dental instead"), the top 3
actions, and anything you couldn't check. Mention that `findings.json` is ready for the fix
and setup skills.

## Judgement notes

- **Owner's choices aren't failures.** Blocking AI *training* bots (GPTBot, ClaudeBot,
  Google-Extended, CCBot) is a legitimate stance and doesn't remove a site from AI search.
  The checks report it as info. Present it that way, and note that Google-Extended also
  stops Gemini app grounding, since this client wants Gemini visibility.
- **llms.txt** is optional and unproven. Mention it; never sell it as a fix.
- **FAQ schema** no longer earns Google rich results for most sites, but it's still clean
  Q&A for machines. Recommend it for that reason only.
- **Big brands and franchises**: if the business shares a name with others, check that AI
  answers are about the right one before counting a mention, and note confusion as a finding.
- **Tone with clients**: the report goes to people who didn't ask to be told their site is
  bad. Be direct about problems and generous about what's working.

## Files

- `references/checklist.md`: every check, with severity, owner, why and fix. Generated by
  `python3 scripts/checks.py --checklist`; edit `CHECKS` in `checks.py`, not the markdown.
- `references/ai-crawlers.md`: AI bots, what each controls, which engine reads which index.
- `references/llm-queries.md`: question design, running the engines, answer and review format.
- `references/presence.md`: listings, mentions, index checks; the no-website path.
- `references/report-client.md`: the client brief's pages, voice and narrative.json fields.
- `references/scoring.md`: weights and formulas.
