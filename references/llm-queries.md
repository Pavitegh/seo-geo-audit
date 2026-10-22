# Asking ChatGPT, Gemini and Claude about the business

This step produces the most persuasive page of the client report: real questions, real
answers, and who got recommended instead. It only persuades if it's fair, so the rules below
are about making the answers look like what a stranger in that city would get.

## 1. Build the question set (queries.json)

Write 8 questions by default (the user may ask for more or fewer). Mix the kinds like this:

| kind | count | What it tests | Example (dentist in Surrey, BC) |
|---|---|---|---|
| `discovery` | 3 | Being recommended when someone is choosing | "Who's the best family dentist in Surrey BC?" |
| `problem` | 2 | Being recommended for a need, not a category | "I chipped a tooth on a Sunday in Surrey, where can I go?" |
| `comparison` | 1 | How AI weighs them against the strongest competitor (scored with branded questions) | "Is Smile Dental or Bright Dental better in Surrey?" |
| `brand` | 1 | What AI says when asked about the business directly | "Is Smile Dental Surrey any good? What do reviews say?" |
| `facts` | 1 | Whether AI has the basic facts right | "What are Smile Dental Surrey's hours and do they take walk-ins?" |

Rules that keep it honest:
- **Name the city or area in every unbranded question.** The engines use your own location
  (IP, account) for "near me", which would describe your city, not the client's.
- **Write like a customer.** Use plain phrasing, the occasional detail ("for a team of 30",
  "open on Sunday"), no SEO keyword stuffing, no business name in discovery or problem
  questions.
- **Use the business's real services.** Base the questions on `business.json` services and
  what the site actually sells. A question about something they don't offer proves nothing.
- For an online-only business, swap the city for the audience: "best bookkeeping software
  for Canadian contractors".
- For a comparison, use a competitor that showed up in your own Google search for the main
  discovery question, or the alternative customers actually weigh up.

```json
[
  {"id": "q1", "kind": "discovery", "text": "Who's the best family dentist in Surrey BC?"},
  {"id": "q2", "kind": "discovery", "text": "..."}
]
```

Show the list to the user once ("Here are the 8 questions I'll ask each AI. Change any?")
and continue with it unless they edit it. They know the client's customers better than you.

## 2. Run them in the browser

Use **Claude in Chrome** (the `mcp__claude-in-chrome__*` tools; read the `chrome-browser`
skill first if it hasn't been read this session). The built-in browser isn't signed in, and
claude.ai needs a login. Open three new tabs of your own (one per engine) and leave the
user's tabs alone.

**Ask every question in a fresh private chat.** Earlier questions in the same chat steer
later answers, and account memory or custom instructions do too. A private chat for each
question avoids both:

| Engine | Fresh private chat, every question | Web search |
|---|---|---|
| ChatGPT | Navigate to `https://chatgpt.com/?temporary-chat=true` | Automatic for local questions (it shows a map and cites sites) |
| Gemini | Navigate to `https://gemini.google.com/app`, then click the **Temporary chat** button. Find it with `find` ("button labelled Temporary chat") each time, because its reference changes and the icon next to it collapses the sidebar | Searches when it decides to; some answers come from memory with no sources. Record which in `mode` |
| Claude | Navigate to `https://claude.ai/new?incognito` | Uses web and places search when the search tool is on; if the first answer shows no "Searched…" step, turn it on in the tools menu |

UI labels move. If a control isn't where the table says, take a screenshot and find it. If a
private mode really isn't available, use a normal new chat, record `mode: normal chat`, and
mention it in the report's method note.

**Before typing in Claude**, look at the input box. An unsent draft of the user's carries
into the incognito box. Note its text, select all and type over it, and when the run is
finished put the draft back in a normal `claude.ai/new` box without sending it. Tell the
user you did.

**Sending.** Click the input box (take its position from a screenshot once; it stays put
between fresh chats), type the question exactly as in `queries.json`, **wait one second**,
then press Enter. Pressing Enter straight after typing is often swallowed by ChatGPT and
Claude. Confirm it sent: the tab title or URL changes to a chat. Submit the same question in
all three tabs, then collect, so the waiting overlaps. ChatGPT and Claude answer in 15–40
seconds. Gemini often sits on "Searching the web" for 60–120 seconds; save the other two
answers meanwhile. If an answer hasn't appeared after 3 minutes, start a fresh private chat
and ask once more. If that stalls too, save the file with `mode: no answer (timed out twice)`
and the single line `No answer.`, which counts as "not named", and say so in the report.

**Collecting.** Use `get_page_text` on each tab. Each chat holds one question, so the page
text is the answer, and it survives the frequent DOM changes that break selector scripts.
An answer is finished when the page shows the engine's footer ("ChatGPT can make mistakes",
"Claude finished the response", or Gemini's text no longer ending at "Gemini said"). Don't
use a waiting loop in `javascript_tool`: it is cut off after 45 seconds, and long return
values are truncated.

**Save only the answer.** Gemini's page text starts with the user's whole sidebar of chat
titles. That's their private history and never goes in an answer file. Keep from the
answer's first sentence to its last line, and drop interface text (map controls, "Convert to
PDF", upgrade prompts). Interactive widgets, such as ChatGPT's "narrow it down"
questionnaires, become one line: `[interactive questionnaire]`. Places/map cards Claude
shows become one bracketed line listing the businesses and ratings, since that's part of
what the user sees.

**Links.** Get cited URLs with a short script (strip query strings: they're tracking noise,
and the extension refuses to return script output that contains them):

```js
JSON.stringify([...new Set([...document.querySelectorAll('main a[href^="http"]')]
  .map(a => a.href.split(/[?#]/)[0]))]
  .filter(u => !/openai\.com|mapbox|anthropic\.com|google\.com\/(intl|maps)|accounts\.google/.test(u)))
```

Gemini's source chips are buttons, not links. Write the source names shown under the answer
into `mode` (for example `sources shown: vanrehab.com, ClinicFinder.ca`) so a citation of the
client's site still counts in your review.

**Tabs.** At the end, close all the tabs you opened in one `browser_batch` of
`tabs_close_mcp` calls. Closing them one call at a time can dissolve the tab group after the
first and leave the rest out of reach; if that happens, tell the user which tabs are still open.

Some answers are a refusal or a request for clarification ("Which part of Surrey?"). Save it
anyway: it counts as "not named", which is the truth of what a customer would see. Don't
re-ask to fish for a better answer.

## 3. Save each answer (ai_answers/<engine>/<qid>.md)

Engines are `chatgpt`, `gemini`, `claude`. Save the text verbatim. Don't tidy it, because
the scripts and the report quote it.

```markdown
---
engine: chatgpt
qid: q1
question: Who's the best family dentist in Surrey BC?
asked_at: 2026-10-21T14:05
mode: temporary chat, web search on
---
<answer text exactly as returned>

## Links in answer
- https://...
- https://...
```

Then run `python3 scripts/mentions.py <dir>`. It finds the business name (and aliases from
`business.json`) and its rank in any list, checks whether the site was cited, and pre-fills
`ai_review.json`.

## 4. Review the answers (ai_review.json)

Read every answer file and fill in its row. Scripts can't do this reliably, and it's what
the report leans on:

- `competitors`: the businesses the answer recommends, in its order, with names cleaned up
  ("Bright Dental Surrey", not "Bright Dental – great for kids"). Leave out directories and
  aggregators (Yelp, Google Maps) unless the answer presents them as the recommendation.
  `candidates` holds the script's guesses to start from.
- `accuracy`: for answers that mention the business, compare every factual claim (hours,
  prices, services, location, founding, owner) with the website and the Business Profile.
  Use `correct`, `partly wrong`, `wrong`, `doesn't know` (the answer only repeats the name
  from the question, e.g. "I don't have information about X"), or `n/a` when it doesn't
  mention them. `doesn't know` matters: name matching alone would count that answer as a mention. Put each
  wrong claim in `errors`, saying what it said and what's true.
  Before you mark a claim wrong, search the crawled pages and the listings for it
  (`grep -l "<claim>" pages/*.html`). If the business's own site or profile says it, the AI
  read it correctly and the error is the business's: record it in `note`, keep it out of
  `errors`, and make it a website or listing finding instead. In the first real audit two
  engines "got the postal code wrong" because the homepage and the location page disagreed.
- `named_in_passing`: set `true` when an unbranded answer names the business without
  recommending it ("it shares space with X", "unlike X, …"). It then counts as not named.
- `sentiment`: `positive`, `neutral`, `negative`, or `n/a`.
- `excerpt`: 1–3 sentences quoted **verbatim** for the client report. Pick the sentence that
  names the business, or for a miss, the one that names who was recommended instead.
- `note`: anything worth telling the user, such as "cited a 2019 Yelp review", "confused
  them with a business of the same name in Ohio" or "said they closed".

Rerun `mentions.py` after adding answers; it keeps rows that are already filled.
