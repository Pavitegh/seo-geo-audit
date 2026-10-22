# seo-geo-audit

A Claude Code skill that audits how visible a business is in Google (SEO), answer boxes
(AEO) and AI assistants (GEO), for a live website or a business with no site, and produces
a scored technical report plus a branded client PDF.

It crawls the site the way search engines and AI crawlers see it, checks listings and reviews,
asks ChatGPT, Gemini and Claude real customer questions in your browser, and records who gets
recommended.

## Install

```bash
git clone https://github.com/Pavitegh/seo-geo-audit.git ~/.claude/skills/seo-geo-audit
```

Requirements: macOS or Linux with Python 3.10+ and Google Chrome. No Python packages.
The AI-answer step uses the Claude in Chrome extension, signed in to ChatGPT, Gemini and Claude.

Optional: a free `PAGESPEED_API_KEY` (Google Cloud → enable PageSpeed Insights API) for
reliable Core Web Vitals.

## Use

Ask Claude something like "audit smiledentalsurrey.ca for SEO and AI visibility" or "what does
ChatGPT say about Joe's Plumbing in Surrey? make a client report". On the first run it asks
for your agency details for the PDF (saved to `config/brand.json`, which isn't committed).

Output lands in `audits/<business>/<date>/` in your current project:
`report.pdf` (client), `report.md` (technical), `findings.json` (input for the fix and setup
skills).

## Scripts

| Script | Does |
|---|---|
| `crawl.py` | crawl, robots.txt per AI bot, sitemaps, llms.txt, bot user-agent test, raw vs rendered HTML |
| `extract.py` | per-page facts (imported by crawl; can rebuild pages.json alone) |
| `speed.py` | PageSpeed Insights / local Lighthouse |
| `checks.py` | ~60 checks → findings.json; `--checklist` prints the registry |
| `mentions.py` | finds the business in saved AI answers, prepares the review sheet |
| `score.py` | pillar, overall and AI-visibility scores |
| `report.py` | report.md, report.html, report.pdf |
