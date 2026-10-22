# AI crawlers and what each robots.txt token controls

Last verified: 2026-10-21, against the vendors' own pages where they exist:
OpenAI `developers.openai.com/api/docs/bots`, Anthropic `support.claude.com/en/articles/8896518`,
Google `developers.google.com/search/docs/crawling-indexing/google-common-crawlers` and
`.../appearance/ai-features`. Re-check them if this date is more than about six months old,
because vendors add and rename tokens. Update `AI_BOTS` in `scripts/common.py` to match.

## The one distinction that matters

Every vendor now separates **training** from **search** from **live fetch**. A business that
wants to be recommended by AI needs the search and live-fetch tokens allowed. Blocking the
training token is a legitimate business choice and does not hide the site from AI answers, so
the audit never marks a training-only block as a visibility problem. It reports it as a
choice the owner made.

| Vendor | Token | Kind | If blocked |
|---|---|---|---|
| OpenAI | `OAI-SearchBot` | search | Site drops out of ChatGPT search answers (navigational links can still appear). **Critical.** |
| OpenAI | `ChatGPT-User` | live fetch | ChatGPT can't open the page when a user asks. OpenAI says robots.txt may not apply to it. High. |
| OpenAI | `GPTBot` | training | Not used to train future models. Owner's choice; info only. |
| Anthropic | `Claude-SearchBot` | search | Lower visibility and accuracy in Claude's search results. **Critical.** |
| Anthropic | `Claude-User` | live fetch | Claude can't fetch the page for a user's question. High. |
| Anthropic | `ClaudeBot` | training | Not used for training. Owner's choice; info only. |
| Google | `Googlebot` | search | Out of Google Search, AI Overviews and AI Mode, and Brave (which Claude uses) follows Googlebot rules too. **Critical.** |
| Google | `Google-Extended` | training + Gemini grounding | Not used to train Gemini **or to ground Gemini app answers**. Doesn't affect Google Search. Medium, because the business explicitly wants Gemini visibility. |
| Perplexity | `PerplexityBot` | search | Out of Perplexity's index. High. |
| Perplexity | `Perplexity-User` | live fetch | Perplexity can't fetch for a user. Medium. |
| Microsoft | `Bingbot` | search | Out of Bing and Copilot, and weakens ChatGPT search, which still pulls from Bing among other sources. **Critical.** |
| Apple | `Applebot` | search | Out of Siri, Spotlight and Apple Intelligence answers. Medium. |
| Apple | `Applebot-Extended` | training | Not used to train Apple models. Info only. |
| Meta | `meta-externalagent` | training | Info only. |
| Meta | `meta-externalfetcher` | live fetch | Meta AI can't fetch for a user. Low. |
| Common Crawl | `CCBot` | training corpus | Info only. Many models train on Common Crawl. |
| DuckDuckGo | `DuckAssistBot` | live fetch | Low. |
| Amazon | `Amazonbot` | search + training | Low (Alexa answers). |

Google-Extended and Applebot-Extended are control tokens, not crawlers. They never show up
in server logs, so read them only from robots.txt.

## Where each engine gets its answers (why off-site work matters)

- **ChatGPT search**: OpenAI's own index plus several outside providers. Bing is still one of
  them, and ChatGPT also checks Google while grounding (2026 log studies, not an OpenAI
  statement). So Bing Webmaster Tools, IndexNow and Google indexing all help.
- **Claude**: its web search is powered mainly by Brave Search (Brave is on Anthropic's
  subprocessor list; 2026 overlap tests found about 80% of Claude's citations in Brave's top
  10). Brave has no webmaster submission tool, and its crawler follows Googlebot rules.
- **Gemini and AI Overviews**: Google's index. Google says there's no special optimization:
  the page must be indexed and allowed a snippet. `nosnippet`, `max-snippet` and
  `data-nosnippet` limit what AI features can quote.
- **All of them** lean heavily on third-party pages: review sites, Reddit, "best X in City"
  roundups, directories and Wikipedia. That's why the off-site presence step exists.

## How the scripts test access

1. **robots.txt (authoritative).** `crawl.py` parses it with `urllib.robotparser` for every
   token above, against `/` and each key page. This is what the vendors honour.
2. **Live fetch with each user-agent (indicative).** `crawl.py` requests the homepage with
   each bot's user-agent string. A 403, 429 or challenge page while the normal browser fetch
   works suggests a firewall or CDN rule (Cloudflare's "Block AI bots" toggle is common).
   This test is **not proof**, because firewalls verify real bots by IP, and our request
   comes from your own machine. Report it as "possibly blocked by firewall — check the CDN's bot
   settings", never as a confirmed block.

## llms.txt

A proposed `/llms.txt` file (a markdown index of the site's key pages for AI tools). Google
has said publicly that it doesn't use it, and no major engine has documented using it for
answers. Some crawlers do fetch it. Treat it as cheap and optional: report whether it exists
as an informational GEO item with near-zero weight, and say so honestly in the client report
rather than selling it as a fix.
