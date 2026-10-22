# Off-site presence (presence.json)

AI assistants and Google build their picture of a business mostly from other websites:
the Business Profile, map apps, directories, reviews, Reddit, local press, "best of" lists.
For a business with no website, this step *is* the audit. For one with a website, it's half
of the GEO story.

Use Claude in Chrome for lookups that need a real browser (Google Maps, the Business Profile
panel); WebSearch/WebFetch are fine for plain pages. Record what a customer would see, and
never sign in, claim, edit or message anything. That's the later setup skill's job, done with
the owner.

## What to look up

Search for the business **name + city** and also **phone number** in quotes. The phone
search surfaces listings with an old name or address, and second Google profiles at the
same address under another name (a side service listed separately, an old brand). Those
split the reviews and confuse AI, so record each one as its own
`Google Business Profile (<name>)` source with a `mismatch`. Then check each source below.

| Source | How to find it | Record |
|---|---|---|
| Google Business Profile | Google search "name city", then the right-hand panel, or Google Maps | found, url, name, address, phone, rating, reviews, categories, hours (bool), photos (approx count), website (bool), description (bool), claimed (the panel shows "Own this business?" when unclaimed → `false`; otherwise `null`, because you can't tell) |
| Apple Maps | Open `https://maps.apple.com/search?query=<name city>` (the web app works without signing in) | found, name, address, category |
| Bing Places / Bing Maps | bing.com/maps search | found, name, address, phone, rating |
| Yelp | yelp.com search (or `site:yelp.com`) | found, url, name, address, phone, rating, reviews |
| Facebook, Instagram, LinkedIn, TikTok, YouTube | Links on the site first, then search | found, url, `"kind": "social"`, last post date in `notes` |
| Industry directories | The 2-4 that matter for this trade: Healthgrades/Zocdoc (medical), Avvo (legal), Houzz/Angi/HomeStars (home services), TripAdvisor/OpenTable (food, travel), Clutch/G2 (B2B), Canadian businesses also YellowPages.ca | found, url, rating, reviews, `"industry": true` |
| BBB | bbb.org search | found, rating (letter grade in `notes`) |

For **mentions**, search `"business name" city` excluding their own site and the
directories above, plus `"business name" site:reddit.com`, plus "best [service] in [city]"
and see whether they appear in the roundup articles that rank. Record each real mention
(not a scraper or spam page) with where, url, a one-line summary and sentiment.

For **index checks** (website path only), run `site:theirdomain.com` on Google and record
the result count. Bing's `site:` operator is unreliable (it can return unrelated pages for
a small site), so on Bing search `theirdomain.com <main service>` and count the results that
are actually from the domain. Record 0 only when neither shows any page of the site.

Scripts run through `javascript_tool` can't return URLs with query strings (the extension
blocks them). Strip them with `a.href.split('?')[0]`, or use `get_page_text`.

When one source has a problem that isn't a plain address or phone difference (wrong hours,
missing website link, a dead email domain), put it in that source's `mismatch` field as a
short phrase. It's reported as written.

For **Wikidata**, search wikidata.org for the name. Most small businesses won't have an
entry, and that's normal.

For a **multi-location** business, record each Google Business Profile as its own source,
named `Google Business Profile (<location>)`. The checks compare names, categories and
websites across them. For **competitor reviews**, take the top 3 non-sponsored businesses
from Google Maps for the main discovery question and record their rating and review count. This gives
the review-count finding a real benchmark.

## File format

```json
{
  "checked_at": "2026-10-21",
  "sources": [
    {"source": "Google Business Profile", "found": true, "url": "https://maps.google.com/?cid=...",
     "name": "Smile Dental Surrey", "address": "123 King George Blvd, Surrey, BC V3T 2W1",
     "phone": "(604) 555-0100", "rating": 4.7, "reviews": 212, "categories": ["Dentist"],
     "hours": true, "photos": 40, "website": true, "description": false, "claimed": null, "notes": ""},
    {"source": "Yelp", "found": true, "url": "...", "name": "...", "phone": "...", "rating": 4.0, "reviews": 18},
    {"source": "Apple Maps", "found": false},
    {"source": "Instagram", "found": true, "kind": "social", "url": "...", "notes": "last post Aug 2026"},
    {"source": "Healthgrades", "found": false, "industry": true}
  ],
  "index": {"google_site_results": 45, "bing_site_results": 0},
  "mentions": [{"where": "Reddit r/surrey", "url": "...", "summary": "Recommended twice for nervous patients", "sentiment": "positive"}],
  "competitor_reviews": [{"name": "Bright Dental", "rating": 4.8, "reviews": 640}],
  "wikidata": {"found": false, "url": null}
}
```

Record every source you checked, including the ones that weren't found (`"found": false`).
A missing listing is a finding. Use the source names exactly as in the table where you can;
`checks.py` matches on them ("Apple Maps", "Bing Places", "Yelp", "Facebook", "Google
Business Profile").

## No website: what changes

- Skip the crawl. `checks.py` reports "The business has a website: fail" and the website
  pillars score 0. That's honest, and it's the strongest argument in the report.
- Take the business facts (name, address, phone, hours, services) from the Business Profile
  and write them into `business.json`. Mark them as such in `notes`, so later steps know they
  aren't confirmed by the owner.
- Be extra thorough on presence. Without a site, these listings are the only facts AI has.
- In the narrative, the first action is almost always "build a simple, fast site with a page
  per service". Second is completing the Business Profile.
