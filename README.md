# seo-geo-audit

A Claude Code skill that audits how visible a local business is in Google (SEO), in answer
boxes (AEO) and in AI assistants (GEO), whether or not it has a website. It produces a full
technical report for you and a short, branded, plain-language brief for the business.

It reads the site the way search engines and AI crawlers do, checks the Google Business
Profile and other listings, asks ChatGPT, Gemini and Claude real customer questions in your
browser, and records who gets recommended instead.

## Install

Put this folder at `~/.claude/skills/seo-geo-audit` (clone or copy it there). Claude Code
picks it up automatically.

Requirements:
- Python 3.10+ (standard library only, nothing to `pip install`)
- Google Chrome or Chromium (found automatically; set `CHROME_PATH` to override)
- The Claude in Chrome extension, signed in to ChatGPT, Gemini and Claude, for the AI
  questions and listings lookups
- Optional: a free `PAGESPEED_API_KEY` (Google Cloud → enable PageSpeed Insights API) for
  page-speed scores
- Optional: poppler (`pdftoppm`) to preview PDF pages; on macOS the built-in PDFKit is used

## Your branding

The client brief carries your agency's name, colours and contact details from
`config/brand.json`. Copy `config/brand.example.json` to `config/brand.json` and fill it in,
or let the skill ask you on its first run. The file and any logo you put in `config/` are
git-ignored, so your branding stays on your machine.

## Use

Ask Claude something like "audit smiledentalsurrey.ca", "what does ChatGPT say about Joe's
Plumbing in Surrey?" or "make an AI visibility report for this business". It works through
eight steps: intake, website check, listings, question set, asking the AI assistants,
scoring, writing, and the summary. See `SKILL.md`.

Output lands in `audits/<business>/<date>/` in your current project:

| File | For |
|---|---|
| `report.pdf` | the business: a ~7-page branded brief in plain language |
| `report.md` | you: every check, evidence, affected URLs, raw AI results |
| `findings.json` | the follow-up fix and setup skills |

## Scripts

| Script | Does |
|---|---|
| `crawl.py` | crawl, robots.txt per AI bot, sitemaps, llms.txt, bot user-agent test, raw vs rendered HTML |
| `extract.py` | per-page facts (imported by crawl; can rebuild pages.json alone) |
| `speed.py` | PageSpeed Insights / local Lighthouse |
| `checks.py` | ~60 checks → findings.json; `--checklist` prints the registry |
| `mentions.py` | finds the business in saved AI answers, prepares the review sheet |
| `score.py` | pillar, overall and AI-visibility scores |
| `report.py`, `brief.py` | report.md (technical) and the branded client brief (report.html → report.pdf), with a plain-language check |
| `pdf_pages.py` | renders PDF pages to images for a final look |
