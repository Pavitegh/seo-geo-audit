"""Run every SEO / AEO / GEO / presence / AI-visibility check and write findings.json.

    python3 checks.py <audit_dir>              run the checks
    python3 checks.py --checklist              print the check registry as markdown

Reads whatever exists in <audit_dir>: business.json (required), crawl.json + pages.json
(website path), speed.json, presence.json, ai_mentions.json + ai_review.json. Checks whose
input is missing come out as "unknown", never as a pass, so a partial run can't flatter.

findings.json is the contract the later fix and setup skills read. Each finding:
  id, pillar, title, status (pass|warn|fail|unknown|na|info), severity, evidence, pages,
  why, fix, owner (site-fix|setup|content), effort (low|medium|high)
"""

import datetime as dt
import os
import re
import sys
import urllib.parse
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import digits, known_phones, known_streets, load_json, norm_address, norm_name, save_json, today  # noqa: E402
from extract import PageParser, is_local_type  # noqa: E402

SEVERITY_WEIGHT = {"critical": 10, "high": 6, "medium": 3, "low": 1, "info": 0}
# Questions that don't name the business. Comparison questions name it, so being mentioned
# there proves nothing; they're judged on accuracy and sentiment with the branded ones.
UNBRANDED = ("discovery", "problem")
PILLARS = ["SEO", "AEO", "GEO", "PRESENCE", "AI"]

# id: (pillar, title, severity, owner, effort, why, fix)
CHECKS = {
    # ---------------- SEO: technical ----------------
    "SEO-01": ("SEO", "Site is served securely (HTTPS)", "high", "site-fix", "low",
               "Browsers flag non-HTTPS sites as unsafe and search engines prefer secure pages.",
               "Install a TLS certificate and 301-redirect every http:// URL to https://."),
    "SEO-02": ("SEO", "No long redirect chains on the homepage", "low", "site-fix", "low",
               "Each hop wastes crawl budget and slows the first visit.",
               "Point links and the domain setup straight at the final URL in one hop."),
    "SEO-03": ("SEO", "robots.txt exists and doesn't block the whole site", "critical", "site-fix", "low",
               "robots.txt is the first file every crawler reads; one wrong line can hide the whole site.",
               "Serve a robots.txt that allows crawling and lists the sitemap."),
    "SEO-04": ("SEO", "XML sitemap exists and is listed in robots.txt", "medium", "site-fix", "low",
               "Sitemaps tell Google, Bing and AI crawlers which pages exist and when they changed.",
               "Generate sitemap.xml (most CMSs do it automatically), add `Sitemap:` to robots.txt, submit it in Search Console and Bing Webmaster Tools."),
    "SEO-05": ("SEO", "Sitemap lists only live, final URLs", "medium", "site-fix", "low",
               "Redirects and errors in the sitemap waste crawls and look neglected.",
               "Remove redirected, broken and noindexed URLs from the sitemap."),
    "SEO-06": ("SEO", "Important pages aren't set to noindex", "critical", "site-fix", "low",
               "A noindex tag removes a page from Google and from every AI answer built on it.",
               "Remove `noindex` from the robots meta tag / X-Robots-Tag on pages that should rank."),
    "SEO-07": ("SEO", "No broken internal links", "high", "site-fix", "low",
               "Broken links strand visitors and crawlers and waste authority.",
               "Fix or redirect each broken URL listed."),
    "SEO-08": ("SEO", "Every page has a unique, well-sized title", "high", "site-fix", "low",
               "The title is the headline in search results and a strong relevance signal.",
               "Write a unique 30-60 character title per page: main topic + location/brand."),
    "SEO-09": ("SEO", "Every page has a meta description", "medium", "content", "low",
               "Descriptions are often used as the search snippet and shape click-through.",
               "Write a unique 70-160 character description per page that answers 'why click'."),
    "SEO-10": ("SEO", "Exactly one H1 per page", "medium", "site-fix", "low",
               "The H1 tells crawlers and readers what the page is about.",
               "Give each page one H1 that states its topic; demote extra H1s to H2."),
    "SEO-11": ("SEO", "Headings follow a logical order", "low", "site-fix", "low",
               "Clean H1>H2>H3 structure helps machines split the page into answerable sections.",
               "Don't skip levels (H1 straight to H4); use headings for structure, not styling."),
    "SEO-12": ("SEO", "Canonical tags are present and point to this site", "medium", "site-fix", "low",
               "Canonicals stop duplicate URLs splitting ranking signals.",
               "Add a self-referencing `<link rel=\"canonical\">` to every page."),
    "SEO-13": ("SEO", "Mobile viewport is set", "high", "site-fix", "low",
               "Google indexes the mobile version first; without a viewport the page renders as desktop on phones.",
               "Add `<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">`."),
    "SEO-14": ("SEO", "Images have alt text", "low", "content", "low",
               "Alt text is how search engines and AI understand images, and it's an accessibility requirement.",
               "Describe each meaningful image in a short alt attribute; use alt=\"\" for decorative ones."),
    "SEO-15": ("SEO", "Pages have enough content", "medium", "content", "medium",
               "Thin pages rarely rank or get quoted; there's nothing to answer from.",
               "Expand key pages to cover the topic fully: what, who it's for, price, process, FAQs."),
    "SEO-16": ("SEO", "No duplicate pages", "medium", "site-fix", "medium",
               "Identical pages compete with each other and dilute signals.",
               "Merge duplicates, or canonicalise them to one URL."),
    "SEO-17": ("SEO", "Every page is linked from somewhere", "low", "site-fix", "low",
               "Orphan pages are hard for crawlers to find and look unimportant.",
               "Link each orphan page from a relevant page or the navigation."),
    "SEO-18": ("SEO", "Core Web Vitals pass on mobile", "high", "site-fix", "medium",
               "Speed and stability are ranking factors and decide whether visitors stay.",
               "Compress and lazy-load images, cut unused JavaScript, reserve space for media; see the speed opportunities listed."),
    "SEO-19": ("SEO", "Social sharing tags (Open Graph) are set", "low", "site-fix", "low",
               "OG tags control how links look when shared and give AI a clean title/image for the brand.",
               "Add og:title, og:description, og:image and og:url to every page."),
    "SEO-20": ("SEO", "Page language is declared", "low", "site-fix", "low",
               "The lang attribute helps engines serve the page to the right audience.",
               "Add `lang=\"en\"` (or the right code) to the `<html>` tag."),
    "SEO-21": ("SEO", "Missing pages return a real 404", "medium", "site-fix", "low",
               "Soft 404s (a 200 'not found' page) fill the index with junk.",
               "Make the server return status 404 for unknown URLs."),
    "SEO-22": ("SEO", "Outbound links work", "low", "content", "low",
               "Dead outbound links look abandoned.", "Update or remove the broken outbound links listed."),
    "SEO-23": ("SEO", "Internal links use the final https URL", "low", "site-fix", "low",
               "Links to http:// or redirecting URLs add a hop on every click and crawl.",
               "Update internal links to the canonical https URL."),
    # ---------------- SEO: local ----------------
    "SEO-L1": ("SEO", "Name, address and phone are on the site", "high", "content", "low",
               "Matching NAP on the site and on listings is how Google and AI tie the business to a place.",
               "Put the exact business name, address and phone in the footer and on the contact page, as text (not an image)."),
    "SEO-L2": ("SEO", "LocalBusiness structured data is complete", "high", "site-fix", "low",
               "LocalBusiness schema hands search engines and AI the facts (address, hours, phone, geo) in machine form.",
               "Add JSON-LD using the most specific LocalBusiness subtype, with name, address, telephone, openingHoursSpecification, geo, url, logo, sameAs."),
    "SEO-L3": ("SEO", "Map or directions link on the site", "low", "content", "low",
               "A map embed or Google Maps link connects the site to the Business Profile.",
               "Embed the Google Map of the Business Profile on the contact page."),
    "SEO-L4": ("SEO", "Location and service area are stated", "medium", "content", "low",
               "'Best X in City' questions need the city on the page to match.",
               "State the city and service areas in the homepage copy, title and a 'Areas we serve' section."),
    # ---------------- AEO ----------------
    "AEO-01": ("AEO", "Content uses question-style headings", "high", "content", "medium",
               "Answer engines match the questions people ask to headings phrased the same way.",
               "Rewrite key section headings as the real questions customers ask ('How much does X cost in City?')."),
    "AEO-02": ("AEO", "Questions are answered directly in 40-60 words", "medium", "content", "medium",
               "Featured snippets, voice assistants and AI lift the first short paragraph after a question.",
               "Under each question heading, open with a 1-3 sentence direct answer, then add detail."),
    "AEO-03": ("AEO", "There's an FAQ section", "medium", "content", "low",
               "FAQs cover the long tail of questions buyers ask before contacting a business.",
               "Add an FAQ (8-15 real customer questions) to the homepage or each service page."),
    "AEO-04": ("AEO", "FAQ content has matching FAQPage schema", "low", "site-fix", "low",
               "Google now shows FAQ rich results only for a few sites, but the markup still hands machines clean Q&A pairs. It must match the visible text.",
               "Add FAQPage JSON-LD whose questions and answers exactly match the visible FAQ."),
    "AEO-05": ("AEO", "Key pages use lists and tables", "low", "content", "low",
               "Steps, lists and comparison tables are the formats engines quote most.",
               "Present processes as numbered steps, options as bullet lists, prices/plans as a table."),
    "AEO-06": ("AEO", "Prices, hours and service area are stated in plain text", "medium", "content", "low",
               "'How much', 'when are they open' and 'do they serve X' are the most common questions about a business.",
               "State hours, starting prices or price ranges, and service areas as plain text on the site."),
    "AEO-07": ("AEO", "No snippet restrictions on key pages", "high", "site-fix", "low",
               "nosnippet / max-snippet / data-nosnippet stop Google (including AI Overviews and AI Mode) from quoting the page.",
               "Remove nosnippet and restrictive max-snippet values from key pages unless legally required."),
    # ---------------- GEO (on-site AI readiness) ----------------
    "GEO-01": ("GEO", "AI search crawlers are allowed in robots.txt", "critical", "site-fix", "low",
               "If OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot or Bingbot are blocked, those engines can't read or cite the site.",
               "Allow the search and user-fetch bots listed in robots.txt (training bots can stay blocked if the owner prefers)."),
    "GEO-02": ("GEO", "AI training crawlers policy", "info", "setup", "low",
               "Blocking training bots (GPTBot, ClaudeBot, Google-Extended, CCBot...) is a business choice; it doesn't remove the site from AI search.",
               "No action needed unless the owner wants their content used for model training."),
    "GEO-03": ("GEO", "Firewall/CDN doesn't block AI bots", "high", "setup", "low",
               "CDN 'block AI bots' switches (e.g. Cloudflare) override robots.txt and silently remove the site from AI answers.",
               "In the CDN/hosting bot settings, allow verified search and user-fetch AI bots."),
    "GEO-04": ("GEO", "Key content is in the HTML without JavaScript", "high", "site-fix", "high",
               "Most AI crawlers don't run JavaScript; content that only appears after scripts run is invisible to them.",
               "Server-render or pre-render key pages (SSR/SSG), or at least put the main copy, headings and JSON-LD in the initial HTML."),
    "GEO-05": ("GEO", "Organization/LocalBusiness entity markup", "high", "site-fix", "low",
               "Entity markup tells AI exactly who the business is, so it doesn't confuse it with similar names.",
               "Add Organization (or LocalBusiness) JSON-LD on the homepage with name, url, logo, contact and sameAs."),
    "GEO-06": ("GEO", "sameAs links connect the site to its profiles", "medium", "site-fix", "low",
               "sameAs ties the website to the Google profile, socials and directories so AI treats them as one entity.",
               "List every official profile URL (GBP, Facebook, Instagram, LinkedIn, Yelp, Wikidata...) in sameAs."),
    "GEO-07": ("GEO", "One consistent business name", "medium", "content", "low",
               "Different spellings across title, schema and site name split the entity in AI's eyes.",
               "Use one exact name everywhere: title tags, schema name, og:site_name, footer and listings."),
    "GEO-08": ("GEO", "About page with hard facts", "medium", "content", "low",
               "AI answers 'who are they / are they legit' from founding year, founders, credentials and location.",
               "Write an About page with founding year, owners, team, credentials, awards, location and what makes the business different."),
    "GEO-09": ("GEO", "Each main service has its own page or section", "medium", "content", "medium",
               "Engines answer 'who does X in City' from pages clearly about X.",
               "Create one page per core service with a clear H1, price range, process, area and FAQs."),
    "GEO-10": ("GEO", "Articles show who wrote them", "medium", "content", "low",
               "Named, credentialed authors are a trust (E-E-A-T) signal for Google and for AI source selection.",
               "Add author bylines with a short bio and link, plus Article/BlogPosting schema with author."),
    "GEO-11": ("GEO", "Copy includes numbers, specifics and sources", "low", "content", "medium",
               "Research on generative engines found adding statistics, quotes and citations raised visibility in AI answers by up to ~40%.",
               "Add concrete numbers (years, jobs done, ratings, prices) and cite sources where claims are made."),
    "GEO-12": ("GEO", "Content shows it's current", "low", "content", "low",
               "Engines prefer fresh sources for anything time-sensitive.",
               "Show 'last updated' dates, keep sitemap lastmod accurate, refresh key pages at least yearly."),
    "GEO-13": ("GEO", "llms.txt file", "info", "site-fix", "low",
               "A proposed index file for AI tools. Google says it doesn't use it and no major engine has confirmed using it for answers; cheap to add, don't expect results from it.",
               "Optionally publish /llms.txt listing the key pages with one-line descriptions."),
    "GEO-14": ("GEO", "Reviews or testimonials appear on the site", "low", "content", "low",
               "Social proof on the site gives AI quotable evidence of quality.",
               "Show real reviews (with source) and link to the Google/Yelp profiles."),
    # ---------------- PRESENCE (off-site) ----------------
    "PRES-01": ("PRESENCE", "Google Business Profile exists and is complete", "critical", "setup", "low",
                "The Business Profile feeds Google Maps, the local pack, AI Overviews and Gemini.",
                "Claim/verify the profile; fill categories, hours, services, description, photos, website and booking links."),
    "PRES-02": ("PRESENCE", "Name, address, phone match across listings", "high", "setup", "medium",
                "Conflicting details make engines unsure which facts are right, so they cite the business less.",
                "Correct every listing to the exact same name, address and phone."),
    "PRES-03": ("PRESENCE", "Strong review rating and volume", "medium", "setup", "high",
                "Ratings and review counts are among the first things AI mentions when recommending a business.",
                "Ask every happy customer for a Google review (link/QR code), reply to all reviews."),
    "PRES-04": ("PRESENCE", "Listed on the main directories", "medium", "setup", "medium",
                "Apple Maps, Bing Places, Yelp and industry directories are sources AI engines read and cite.",
                "Claim the missing listings with identical NAP details."),
    "PRES-05": ("PRESENCE", "Active social profiles", "low", "setup", "medium",
                "Profiles confirm the entity exists and is active.", "Keep 2+ relevant profiles active and linked from the site."),
    "PRES-06": ("PRESENCE", "Mentioned by third parties", "medium", "content", "high",
                "AI engines lean heavily on Reddit, 'best of' roundups, local news and review sites when choosing who to recommend.",
                "Get into local 'best X in City' lists, local press, partner sites and genuine community discussions."),
    "PRES-07": ("PRESENCE", "Site is indexed by Google", "critical", "setup", "low",
                "Not in Google means not in Gemini, AI Overviews or (via Brave, which follows Google's rules) Claude.",
                "Verify the site in Google Search Console, submit the sitemap, request indexing."),
    "PRES-08": ("PRESENCE", "Site is indexed by Bing", "high", "setup", "low",
                "Bing feeds Copilot and is one of ChatGPT's search sources.",
                "Verify in Bing Webmaster Tools (can import from Search Console), submit the sitemap, enable IndexNow."),
    "PRES-09": ("PRESENCE", "Wikidata / Wikipedia entry", "info", "setup", "medium",
                "Knowledge-graph entries anchor the entity, but only notable businesses qualify.",
                "If the business meets notability rules, create a Wikidata item with official links."),
    "SITE-00": ("SEO", "The business has a website", "critical", "site-fix", "high",
                "Without a site there's nothing for search engines or AI to cite as the official source.",
                "Build a fast, server-rendered site with a page per service, location info, FAQs and LocalBusiness schema."),
    # ---------------- AI visibility (measured) ----------------
    "AI-01": ("AI", "AI engines recommend the business for unbranded questions", "critical", "content", "high",
              "This is the outcome everything else serves: being named when someone asks for a recommendation.",
              "Work through the GEO, AEO and presence fixes; the biggest levers are usually third-party mentions and reviews."),
    "AI-02": ("AI", "Every engine knows the business", "high", "content", "high",
              "Each engine uses different sources (ChatGPT: own index + Bing and others; Claude: Brave; Gemini: Google).",
              "Close the gap for the engine named: Bing Webmaster Tools for ChatGPT/Copilot, Google indexing for Gemini/Claude."),
    "AI-03": ("AI", "AI states the business's facts correctly", "high", "content", "medium",
              "Wrong hours, prices or services in AI answers send customers away or set false expectations.",
              "Fix the source the AI took the wrong fact from (old listing, outdated page) and state the fact clearly on the site."),
    "AI-04": ("AI", "AI describes the business positively", "medium", "setup", "high",
              "AI summarises reviews and discussions; negative themes repeat in every answer.",
              "Address recurring complaints, respond to reviews, and generate fresh positive reviews."),
    "AI-05": ("AI", "AI cites the business's own website", "medium", "content", "medium",
              "When the site is the cited source, the business controls the facts and gets the click.",
              "Make the site the best answer: direct answers, specific facts, schema, crawlable HTML."),
}


def effective(row, review):
    """An answer as scored: a name dropped in passing ("it shares space with X") isn't a recommendation."""
    rv = review.get((row["engine"], row["qid"]), {})
    if rv.get("named_in_passing"):
        return {**row, "mentioned": False, "rank": None}
    return row


def registry_markdown():
    lines = ["# Check registry", "",
             "Generated by `python3 scripts/checks.py --checklist`. Edit the CHECKS table in checks.py, then regenerate.", "",
             "Severity weights: critical 10, high 6, medium 3, low 1, info 0. Owner says which later skill fixes it:",
             "`site-fix` (website changes), `setup` (accounts, listings, CDN), `content` (writing).", ""]
    for pillar in PILLARS:
        lines += [f"## {pillar}", "", "| ID | Check | Severity | Owner | Effort | Why it matters | Fix |", "|---|---|---|---|---|---|---|"]
        for cid, (p, title, sev, owner, effort, why, fix) in CHECKS.items():
            if p == pillar:
                lines.append(f"| {cid} | {title} | {sev} | {owner} | {effort} | {why} | {fix} |")
        lines.append("")
    return "\n".join(lines)


class Audit:
    def __init__(self, d):
        self.dir = d
        self.business = load_json(os.path.join(d, "business.json"))
        if not self.business:
            sys.exit("business.json is missing. Write it first (see SKILL.md, step 1).")
        self.crawl = load_json(os.path.join(d, "crawl.json"))
        self.pages = [p for p in (load_json(os.path.join(d, "pages.json"), []) or []) if "parse_error" not in p]
        self.speed = load_json(os.path.join(d, "speed.json"))
        self.presence = load_json(os.path.join(d, "presence.json"))
        self.ai = load_json(os.path.join(d, "ai_mentions.json"))
        self.review = load_json(os.path.join(d, "ai_review.json"))
        self.findings = []
        self._text = {}
        self.local = self.business.get("type", "local") in ("local", "both")

    # ---- helpers ----
    def add(self, cid, status, evidence="", pages=None, severity=None, **extra):
        pillar, title, sev, owner, effort, why, fix = CHECKS[cid]
        self.findings.append({"id": cid, "pillar": pillar, "title": title, "status": status,
                              "severity": severity or sev, "evidence": evidence, "pages": (pages or [])[:15],
                              "why": why, "fix": extra.pop("fix", fix), "owner": owner, "effort": effort, **extra})

    def text(self, page):
        """Full visible text of a crawled page, re-parsed from the saved HTML."""
        pid = page["id"]
        if pid not in self._text:
            meta = next((p for p in self.crawl["pages"] if p["id"] == pid), None)
            txt = ""
            if meta and meta.get("html_file"):
                with open(os.path.join(self.dir, meta["html_file"]), encoding="utf-8") as f:
                    pp = PageParser()
                    pp.feed(f.read())
                    pp.close()
                txt = " ".join(b["text"] for b in pp.blocks)
            self._text[pid] = txt
        return self._text[pid]

    def all_text(self):
        return " ".join(self.text(p) for p in self.pages)

    def entities(self):
        return [(p["url"], e) for p in self.pages for e in p.get("schema", [])]

    @property
    def home(self):
        return self.pages[0] if self.pages else None

    # ---- website checks ----
    def seo(self):
        c, pages, home = self.crawl, self.pages, self.home
        h = c["https"]
        if h["final_scheme"] != "https":
            self.add("SEO-01", "fail", "The site loads over plain http.")
        elif not h["http_redirects_to_https"]:
            self.add("SEO-01", "warn", "https works, but http:// doesn't redirect to it.")
        else:
            self.add("SEO-01", "pass", "https with an http → https redirect.")

        chain = h["home_redirect_chain"]
        self.add("SEO-02", "warn" if len(chain) >= 2 else "pass",
                 f"{len(chain)} redirect hop(s) to reach the homepage: " + " → ".join(x["to"] for x in chain) if chain else "No redirects.")

        star_blocked = any(not b["allowed_home"] for b in c["bots"] if b["token"] == "Googlebot")
        if not c["robots"]["present"]:
            self.add("SEO-03", "warn", f"No robots.txt (HTTP {c['robots']['status']}). Crawlers assume everything is allowed.", severity="low")
        elif star_blocked:
            self.add("SEO-03", "fail", "robots.txt blocks Googlebot from the homepage.")
        else:
            self.add("SEO-03", "pass", "robots.txt present and the homepage is crawlable.")

        sm = c["sitemaps"]
        if sm["url_count"] == 0:
            self.add("SEO-04", "fail", "No XML sitemap found at the usual locations or in robots.txt.")
        elif not c["robots"]["sitemaps"]:
            self.add("SEO-04", "warn", f"Sitemap found ({sm['url_count']} URLs) but not referenced in robots.txt.", severity="low")
        else:
            self.add("SEO-04", "pass", f"Sitemap with {sm['url_count']} URLs, listed in robots.txt.")

        if sm["url_count"]:
            bad = [p for p in c["pages"] if p.get("in_sitemap") and (p["status"] != 200 or p["redirects"])]
            checked = sum(1 for p in c["pages"] if p.get("in_sitemap"))
            self.add("SEO-05", "warn" if bad else "pass",
                     f"{len(bad)} of {checked} crawled sitemap URLs redirect or error." if bad else f"{checked} crawled sitemap URLs all return 200.",
                     [f"{p['url']} ({p['status']}{' redirect' if p['redirects'] else ''})" for p in bad])

        noidx = [p["url"] for p in pages if "noindex" in (p.get("robots_meta") or "") or "noindex" in (p.get("x_robots_tag") or "").lower()]
        if home and home["url"] in noidx:
            self.add("SEO-06", "fail", "The homepage is set to noindex.", noidx)
        elif noidx:
            self.add("SEO-06", "warn", f"{len(noidx)} page(s) are noindex. Fine for thank-you/admin pages; a problem if any should rank.", noidx, severity="medium")
        else:
            self.add("SEO-06", "pass", "No crawled page is noindexed.")

        broken = c["broken_internal"]
        self.add("SEO-07", "fail" if broken else "pass",
                 f"{len(broken)} internal link target(s) return errors." if broken else "No broken internal links among crawled pages.",
                 [f"{b['url']} ({b['status']}), linked from {b['linked_from'][0]}" for b in broken])

        titles = Counter(p.get("title") for p in pages if p.get("title"))
        missing = [p["url"] for p in pages if not p.get("title")]
        dupes = [p["url"] for p in pages if p.get("title") and titles[p["title"]] > 1]
        badlen = [f"{p['url']} ({len(p['title'])} chars)" for p in pages if p.get("title") and not 15 <= len(p["title"]) <= 65]
        status = "fail" if missing else ("warn" if dupes or badlen else "pass")
        self.add("SEO-08", status, f"{len(missing)} missing, {len(dupes)} duplicated, {len(badlen)} too short/long, of {len(pages)} pages.",
                 missing + dupes + badlen)

        nodesc = [p["url"] for p in pages if not (p.get("meta_description") or "").strip()]
        share = len(nodesc) / len(pages) if pages else 0
        self.add("SEO-09", "fail" if share > 0.5 else ("warn" if nodesc else "pass"),
                 f"{len(nodesc)} of {len(pages)} pages have no meta description.", nodesc)

        badh1 = [f"{p['url']} ({len(p['h1'])} H1s)" for p in pages if len(p.get("h1", [])) != 1]
        home_bad = home and len(home.get("h1", [])) == 0
        self.add("SEO-10", "fail" if home_bad else ("warn" if badh1 else "pass"),
                 ("The homepage has no H1. " if home_bad else "") + f"{len(badh1)} page(s) without exactly one H1.", badh1)

        skipped = []
        for p in pages:
            prev = 0
            for hd in p.get("headings", []):
                if prev and hd["level"] > prev + 1:
                    skipped.append(f"{p['url']} (H{prev} → H{hd['level']})")
                    break
                prev = hd["level"]
        self.add("SEO-11", "warn" if len(skipped) > len(pages) * 0.3 else "pass",
                 f"{len(skipped)} page(s) skip heading levels.", skipped)

        nocanon = [p["url"] for p in pages if not p.get("canonical")]
        offsite = [f"{p['url']} → {p['canonical']}" for p in pages if p.get("canonical")
                   and urllib.parse.urlsplit(p["canonical"]).hostname
                   and urllib.parse.urlsplit(p["canonical"]).hostname.removeprefix("www.") != c["host"]]
        if offsite:
            self.add("SEO-12", "fail", f"{len(offsite)} page(s) canonicalise to another domain.", offsite, severity="high")
        else:
            self.add("SEO-12", "warn" if len(nocanon) > len(pages) * 0.3 else "pass",
                     f"{len(nocanon)} of {len(pages)} pages lack a canonical tag.", nocanon, severity="low" if nocanon else None)

        self.add("SEO-13", "pass" if home and home.get("viewport") else "fail",
                 f"viewport: {home.get('viewport')}" if home and home.get("viewport") else "No viewport meta tag on the homepage.")

        imgs = sum(p.get("images", 0) for p in pages)
        noalt = sum(p.get("images_missing_alt", 0) for p in pages)
        ratio = noalt / imgs if imgs else 0
        self.add("SEO-14", "warn" if ratio > 0.2 else "pass", f"{noalt} of {imgs} images have no alt attribute.",
                 [p["url"] for p in pages if p.get("images_missing_alt")], severity="medium" if ratio > 0.5 else None)

        thin = [f"{p['url']} ({p['words']} words)" for p in pages if p.get("words", 0) < 150
                and not re.search(r"contact|thank|login|cart|checkout|privacy|terms", p["url"])]
        self.add("SEO-15", "warn" if len(thin) > max(1, len(pages) * 0.3) else "pass",
                 f"{len(thin)} page(s) under 150 words.", thin)

        hashes = defaultdict(list)
        for p in pages:
            if p.get("text_hash"):
                hashes[p["text_hash"]].append(p["url"])
        dup_groups = [g for g in hashes.values() if len(g) > 1]
        self.add("SEO-16", "warn" if dup_groups else "pass", f"{len(dup_groups)} group(s) of identical pages.",
                 [" = ".join(g[:3]) for g in dup_groups])

        orphans = [p["url"] for p in pages if p.get("in_sitemap") and p.get("inlinks", 0) == 0 and p is not home]
        self.add("SEO-17", "warn" if orphans else "pass", f"{len(orphans)} sitemap page(s) with no internal links pointing at them (within the crawl).", orphans)

        self.speed_check()

        og = (home or {}).get("og", {})
        miss = [k for k in ("og:title", "og:image", "og:description") if not og.get(k)]
        self.add("SEO-19", "warn" if miss else "pass", f"Homepage missing: {', '.join(miss)}" if miss else "Homepage has OG title, description and image.")

        self.add("SEO-20", "pass" if home and home.get("lang") else "warn",
                 f"lang=\"{home.get('lang')}\"" if home and home.get("lang") else "No lang attribute on <html>.")

        s404 = c["soft_404"]
        self.add("SEO-21", "pass" if s404["ok"] else "warn", f"A made-up URL returned HTTP {s404['status']}.")

        ext = c.get("external_links", [])
        dead = [f"{e['url']} ({e['status'] or e['error']}) on {e['on']}" for e in ext
                if (e["status"] in (404, 410) or (e["status"] or 0) >= 500 or (e["error"] and "Name" in e["error"]))]
        self.add("SEO-22", "warn" if dead else "pass", f"{len(dead)} of {len(ext)} sampled outbound links are dead.", dead)

        if h["final_scheme"] == "https":
            insecure = sorted({l["url"] for p in pages for l in p.get("internal_links", []) if l["url"].startswith("http://")})
            self.add("SEO-23", "warn" if insecure else "pass", f"{len(insecure)} internal link target(s) use http://.", insecure)

    def speed_check(self):
        if not self.speed or not [p for p in self.speed["pages"] if "error" not in p]:
            err = (self.speed or {}).get("pages", [{}])[0].get("error", "speed.py not run") if self.speed else "speed.py not run"
            self.add("SEO-18", "unknown", f"Not measured: {err}. Set PAGESPEED_API_KEY and rerun speed.py.")
            return
        worst, evidence, pages = "pass", [], []
        for p in self.speed["pages"]:
            if "error" in p:
                continue
            fm = p["field"]["metrics"]
            core = {k: v for k, v in fm.items() if k in ("LCP", "INP", "CLS")}
            if core:
                cats = {k: v["category"] for k, v in core.items()}
                evidence.append(f"{p['url']}: real users ({p['field']['scope']}) " + ", ".join(f"{k} {v}" for k, v in cats.items()))
                if "SLOW" in cats.values():
                    worst = "fail"
                elif "AVERAGE" in cats.values() and worst == "pass":
                    worst = "warn"
            else:
                perf = p["categories"].get("performance")
                lab = p["lab"]
                evidence.append(f"{p['url']}: lab score {perf}/100, LCP {lab.get('LCP', {}).get('display')}, "
                                f"CLS {lab.get('CLS', {}).get('display')}, TBT {lab.get('TBT', {}).get('display')} (no real-user data)")
                if perf is not None and perf < 50:
                    worst = "fail"
                elif perf is not None and perf < 90 and worst == "pass":
                    worst = "warn"
            pages += [f"{o['title']} (~{round((o['savings_ms'] or 0) / 1000, 1)}s)" for o in p.get("opportunities", [])[:3]]
        self.add("SEO-18", worst, " | ".join(evidence), pages, severity="medium" if worst == "warn" else None)

    def local_seo(self):
        b, text = self.business, self.all_text()
        phones, streets = known_phones(b), known_streets(b)
        site_digits = re.sub(r"\D", "", text)
        site_phones = {digits(t) for p in self.pages for t in p.get("tel_links", []) + p.get("phones_in_text", [])}
        norm_text = norm_address(text)
        phones_found = [p for p in phones if p in site_phones or p in site_digits]
        streets_found = [s for s in streets if s and s in norm_text]
        found_name = norm_name(b["name"]) in norm_name(text)
        if not phones and not streets:
            self.add("SEO-L1", "unknown", "No phone/address in business.json to compare against.")
        else:
            multi = len(streets) > 1 or len(phones) > 1
            missing = []
            if not found_name:
                missing.append("business name")
            if len(streets_found) < len(streets):
                missing.append(f"{len(streets) - len(streets_found)} of {len(streets)} address(es)")
            if len(phones_found) < len(phones):
                missing.append(f"{len(phones) - len(phones_found)} of {len(phones)} phone number(s)")
            none_found = not streets_found or not phones_found
            self.add("SEO-L1", "warn" if missing else "pass",
                     ("Not found on the site as text: " + ", ".join(missing) + "." if missing else
                      f"Name, {'all ' + str(len(streets)) + ' addresses' if multi else 'street address'} and "
                      f"{'all phones' if multi else 'phone'} appear on the site."),
                     [s for s in streets if s not in streets_found] + [p for p in phones if p not in phones_found],
                     severity="high" if none_found else ("medium" if missing else None))

        locals_ = [(u, e) for u, e in self.entities() if is_local_type(e["types"])]
        if not locals_:
            orgs = [e for _, e in self.entities() if "Organization" in e["types"]]
            self.add("SEO-L2", "fail", "No LocalBusiness (or subtype) JSON-LD found." + (" There is a plain Organization entity." if orgs else ""))
        else:
            u, e = locals_[0]
            need = {"name": e.get("name"), "address": e.get("address"), "telephone": e.get("telephone"),
                    "opening hours": e.get("has_hours"), "geo": e.get("has_geo")}
            gaps = [k for k, v in need.items() if not v]
            self.add("SEO-L2", "warn" if gaps else "pass",
                     f"{'/'.join(e['types'])} on {u}" + (f"; missing: {', '.join(gaps)}" if gaps else " with all key fields."),
                     severity="medium" if gaps else None)

        has_map = any(p.get("map_embed") or "Google Maps" in p.get("review_links", {}) or "Google Business Profile" in p.get("review_links", {}) for p in self.pages)
        self.add("SEO-L3", "pass" if has_map else "warn", "Map embed or Google Maps link found." if has_map else "No map embed or Google Maps link.")

        city = (b.get("city") or "").lower()
        home_txt = ((self.home or {}).get("title") or "") + " " + self.text(self.home) if self.home else ""
        city_on_home = city and city in home_txt.lower()
        area = any(p.get("has_area_text") for p in self.pages)
        self.add("SEO-L4", "pass" if city_on_home and area else "warn",
                 f"City '{b.get('city')}' on homepage: {'yes' if city_on_home else 'no'}; service-area wording: {'yes' if area else 'no'}.")

    def aeo(self):
        pages = self.pages
        qs = [(p["url"], q) for p in pages for q in p.get("questions", [])]
        n = len(qs)
        self.add("AEO-01", "fail" if n == 0 else ("warn" if n < 3 else "pass"),
                 f"{n} question-style heading(s) across {len(pages)} pages.", sorted({u for u, _ in qs}))

        if n:
            good = [q for _, q in qs if 20 <= q["first_answer_words"] <= 80]
            long_ = [f"{u}: \"{q['question'][:70]}\" ({q['first_answer_words']} words)" for u, q in qs if q["first_answer_words"] > 80]
            none = [f"{u}: \"{q['question'][:70]}\"" for u, q in qs if q["first_answer_words"] < 20]
            share = len(good) / n
            self.add("AEO-02", "pass" if share >= 0.6 else "warn",
                     f"{len(good)} of {n} questions open with a 20-80 word answer; {len(long_)} too long, {len(none)} with no direct answer.",
                     long_ + none)
        else:
            self.add("AEO-02", "fail", "No question headings, so no direct answers to lift.")

        faq_pages = [p["url"] for p in pages if "faq" in p["url"].lower() or p.get("faq_like_elements", 0) > 0 or len(p.get("questions", [])) >= 3]
        self.add("AEO-03", "pass" if faq_pages else "warn", f"FAQ-style content on {len(faq_pages)} page(s)." if faq_pages else "No FAQ section found.", faq_pages)

        faq_schema = [(u, e) for u, e in self.entities() if "FAQPage" in e["types"]]
        if not faq_pages and not faq_schema:
            self.add("AEO-04", "na", "No FAQ content yet.")
        elif faq_schema:
            visible = " ".join(self.text(p) for p in pages if p["url"] in {u for u, _ in faq_schema}).lower()
            unmatched = [q for _, e in faq_schema for q in e.get("questions", []) if q.lower()[:40] not in visible]
            self.add("AEO-04", "warn" if unmatched else "pass",
                     f"FAQPage schema on {len(faq_schema)} page(s); {len(unmatched)} schema question(s) not found in visible text.",
                     unmatched, severity="medium" if unmatched else None)
        else:
            self.add("AEO-04", "warn", "FAQ content exists but has no FAQPage schema.", faq_pages)

        key = [p for p in pages if p["url"] in self.crawl["key_pages"]]
        structured = [p for p in key if p.get("lists", 0) - 2 > 0 or p.get("tables", 0) > 0]  # minus ~2 nav/footer lists
        self.add("AEO-05", "pass" if key and len(structured) >= len(key) / 2 else "warn",
                 f"{len(structured)} of {len(key)} key pages use content lists or tables beyond navigation.")

        facts = {"hours": any(p.get("has_hours_text") for p in pages), "prices": any(p.get("has_price_text") for p in pages),
                 "service area": any(p.get("has_area_text") for p in pages)}
        if not self.local:
            facts.pop("hours")
        missing = [k for k, v in facts.items() if not v]
        self.add("AEO-06", "pass" if not missing else ("fail" if len(missing) == len(facts) else "warn"),
                 f"Stated in plain text: {', '.join(k for k, v in facts.items() if v) or 'none'}. Missing: {', '.join(missing) or 'none'}.")

        restricted = [f"{p['url']} ({p.get('robots_meta')})" for p in key
                      if re.search(r"nosnippet|max-snippet\s*:\s*(0|[1-4]\d?)\b", p.get("robots_meta") or "")]
        partial = [f"{p['url']} ({p['nosnippet_elements']} data-nosnippet blocks)" for p in key if p.get("nosnippet_elements")]
        self.add("AEO-07", "fail" if restricted else ("warn" if partial else "pass"),
                 "Snippet restrictions on key pages." if restricted or partial else "No snippet restrictions on key pages.",
                 restricted + partial, severity="medium" if partial and not restricted else None)

    def geo(self):
        c, pages = self.crawl, self.pages
        blocked = [b for b in c["bots"] if b["kind"] != "training" and b["blocked_paths"]]
        if blocked:
            worst = max(blocked, key=lambda b: SEVERITY_WEIGHT[b["severity"]])["severity"]
            self.add("GEO-01", "fail", "Blocked in robots.txt: " + "; ".join(
                f"{b['token']} ({b['vendor']} {b['kind']}) via {b['blocked_paths'][0]['rule']} on {b['blocked_paths'][0]['path']}" for b in blocked),
                severity=worst)
        else:
            self.add("GEO-01", "pass", "All AI search and user-fetch bots may crawl the homepage and key pages.")

        trained = [b["token"] for b in c["bots"] if b["kind"] == "training" and b["blocked_paths"]]
        sig = c["robots"].get("content_signals")
        self.add("GEO-02", "info", (f"Training bots blocked: {', '.join(trained)}." if trained else "No training bots blocked.")
                 + (f" Content-Signal: {'; '.join(sig)}." if sig else ""))

        mode = c.get("ua_test_mode")
        if mode == "selective":
            sus = [f"{b['token']} (HTTP {b['ua_test']['status']}{', challenge page' if b['ua_test']['challenge'] else ''})"
                   for b in c["bots"] if b.get("ua_test", {}).get("suspect")]
            self.add("GEO-03", "warn", "Requests with these AI user-agents were refused while search-engine ones weren't, "
                     "which points at a firewall/CDN AI-bot rule. Confirm in the CDN's bot settings: " + ", ".join(sus))
        elif mode == "inconclusive":
            self.add("GEO-03", "unknown", "The firewall refuses unverified bots, including our test Googlebot, so it checks real bots by IP. "
                     "This test can't tell whether AI bots are allowed; check the CDN's bot settings (e.g. Cloudflare → Security → Bots).")
        elif mode == "clean":
            self.add("GEO-03", "pass", "Homepage served normally to every AI bot user-agent tested.")
        else:
            self.add("GEO-03", "unknown", "Bot user-agent test not run; rerun crawl.py.")

        rend = [r for r in c.get("render", []) if "rendered_words" in r]
        if not rend:
            self.add("GEO-04", "unknown", "Rendered comparison not run (Chrome missing or --render 0).")
        else:
            worst = min(rend, key=lambda r: r["raw_ratio"] if r["raw_ratio"] is not None else 1)
            lost_h1 = [r["url"] for r in rend if r["rendered_h1"] and not r["raw_h1"]]
            lost_schema = [r["url"] for r in rend if set(r["rendered_schema_types"]) - set(r["raw_schema_types"])]
            ratio = worst["raw_ratio"] if worst["raw_ratio"] is not None else 1
            status = "fail" if ratio < 0.25 or lost_h1 else ("warn" if ratio < 0.5 or lost_schema else "pass")
            ev = "; ".join(f"{r['url']}: {r['raw_words']} words without JS vs {r['rendered_words']} in a browser" for r in rend)
            if lost_h1:
                ev += f". H1 only appears after JavaScript on {len(lost_h1)} page(s)"
            if lost_schema:
                ev += f". Schema only added by JavaScript on {len(lost_schema)} page(s)"
            self.add("GEO-04", status, ev, lost_h1 + lost_schema, severity="medium" if status == "warn" else None)

        ents = [(u, e) for u, e in self.entities() if "Organization" in e["types"] or is_local_type(e["types"])]
        if not ents:
            self.add("GEO-05", "fail", "No Organization or LocalBusiness entity in the structured data.")
        else:
            u, e = ents[0]
            gaps = [k for k, v in (("name", e.get("name")), ("logo", e.get("has_logo")), ("url", e.get("url"))) if not v]
            self.add("GEO-05", "warn" if gaps else "pass", f"{'/'.join(e['types'])} on {u}" + (f"; missing {', '.join(gaps)}" if gaps else ""),
                     severity="medium" if gaps else None)

        same = sorted({s for _, e in ents for s in e.get("sameAs", [])})
        socials = sorted({v for p in pages for v in list(p.get("socials", {}).values()) + list(p.get("review_links", {}).values())})
        not_in = [s for s in socials if not any(urllib.parse.urlsplit(s).netloc in x for x in same)]
        self.add("GEO-06", "pass" if len(same) >= 2 else ("warn" if same else "fail"),
                 f"{len(same)} sameAs link(s). Profiles linked on the site but missing from sameAs: {len(not_in)}.", not_in)

        names = {}
        for _, e in self.entities():
            if e.get("name") and ("Organization" in e["types"] or is_local_type(e["types"]) or "WebSite" in e["types"]):
                names[e["name"]] = "schema"
        home = self.home or {}
        if home.get("og", {}).get("og:site_name"):
            names[home["og"]["og:site_name"]] = "og:site_name"
        target = norm_name(self.business["name"])
        off = [f"\"{n}\" ({src})" for n, src in names.items() if target not in norm_name(n) and norm_name(n) not in target]
        self.add("GEO-07", "warn" if off else ("pass" if names else "unknown"),
                 f"Name variants found: {', '.join(off)}" if off else (f"Consistent: {', '.join(names)}" if names else "No machine-readable site name found."))

        about = next((p for p in pages if re.search(r"about|our-story|who-we-are|team", p["url"].lower())), None)
        founded = any(e.get("foundingDate") for _, e in self.entities()) or any(p.get("founded_text") for p in pages)
        if not about:
            self.add("GEO-08", "fail", "No About page found." + (" A founding year is mentioned elsewhere." if founded else ""))
        else:
            ok = about["words"] >= 250 and founded
            self.add("GEO-08", "pass" if ok else "warn",
                     f"{about['url']}: {about['words']} words; founding year {'found' if founded else 'not found'}.", [about["url"]])

        services = self.business.get("services") or []
        if services:
            heads = " | ".join(" ".join([p.get("title") or ""] + [h["text"] for h in p.get("headings", []) if h["level"] <= 2]) for p in pages).lower()
            miss = [s for s in services if not all(w in heads for w in s.lower().split()[:2])]
            self.add("GEO-09", "warn" if miss else "pass", f"No page title/H1/H2 about: {', '.join(miss)}." if miss else "Every listed service has a page or section heading.", miss)
        else:
            self.add("GEO-09", "unknown", "No services listed in business.json.")

        articles = [p for p in pages if re.search(r"/(blog|news|articles?|posts?|insights|resources)/.+", p["url"])
                    or any(t in ("Article", "BlogPosting", "NewsArticle") for e in p.get("schema", []) for t in e["types"])]
        if not articles:
            self.add("GEO-10", "na", "No blog or article pages found.")
        else:
            authored = [p for p in articles if p.get("author_meta") or any(e.get("author") for e in p.get("schema", []))]
            self.add("GEO-10", "pass" if len(authored) >= 0.7 * len(articles) else "warn",
                     f"{len(authored)} of {len(articles)} articles name an author.", [p["url"] for p in articles if p not in authored])

        key = [p for p in pages if p["url"] in c["key_pages"]]
        stats = sum(p.get("stats_count", 0) for p in key)
        self.add("GEO-11", "pass" if stats >= 5 else "warn",
                 f"{stats} specific figures (percentages, counts, 'X years', 'N+ customers') across {len(key)} key pages.")

        dates = []
        for p in pages:
            for v in [p.get("modified"), p.get("published")] + p.get("time_tags", []) + [e.get("dateModified") for e in p.get("schema", [])]:
                if v:
                    dates.append(v[:10])
        dates += [u["lastmod"][:10] for u in c["sitemaps"]["urls"] if u.get("lastmod")]
        # future dates are usually event listings, not edits
        valid = sorted(d for d in dates if re.match(r"\d{4}-\d{2}-\d{2}$", d) and d <= today())
        if not valid:
            self.add("GEO-12", "warn", "No dates found on pages, schema or sitemap.")
        else:
            newest = valid[-1]
            age = (dt.date.today() - dt.date.fromisoformat(newest)).days
            self.add("GEO-12", "pass" if age <= 365 else "warn", f"Most recent date signal: {newest} ({age} days ago).")

        l = c["llms_txt"]
        self.add("GEO-13", "info", f"/llms.txt present ({l['bytes']} bytes)." if l["present"] else "No /llms.txt (optional).")

        txt = self.all_text().lower()
        proof = any(p.get("review_links") for p in pages) or any(e.get("has_rating") for _, e in self.entities()) or re.search(r"testimonial|what our (clients|customers) say|reviews?\b", txt)
        self.add("GEO-14", "pass" if proof else "warn", "Reviews/testimonials or review-site links found." if proof else "No reviews or testimonials on the site.")

    # ---- off-site ----
    def presence_checks(self):
        pr, b = self.presence, self.business
        ids = ["PRES-01", "PRES-02", "PRES-03", "PRES-04", "PRES-05", "PRES-06", "PRES-07", "PRES-08", "PRES-09"]
        if not pr:
            for i in ids:
                if not (i in ("PRES-07", "PRES-08") and not b.get("website")):
                    self.add(i, "unknown", "presence.json not written yet (step 3).")
            return
        src = {s["source"].lower(): s for s in pr.get("sources", [])}
        gbps = [s for k, s in src.items() if "google" in k and ("business" in k or "maps" in k)]
        gbp_found = [g for g in gbps if g.get("found")]
        gbp = gbp_found[0] if gbp_found else None
        if not self.local:
            self.add("PRES-01", "na", "Online-only business; a Business Profile is optional.")
        elif not gbp_found:
            self.add("PRES-01", "fail", "No Google Business Profile found.")
        else:
            gaps = []
            for g in gbp_found:
                label = g["source"].replace("Google Business Profile", "").strip(" ()") or "profile"
                miss = [k for k in ("hours", "categories", "photos", "website") if not g.get(k)]
                if g.get("claimed") is False:
                    miss.insert(0, "unclaimed")
                if miss:
                    gaps.append(f"{label}: {', '.join(miss)}")
            cats = {(g.get("categories") or [None])[0] for g in gbp_found} - {None}
            if len(cats) > 1:
                gaps.append(f"primary categories differ ({', '.join(sorted(cats))})")
            names = {g.get("name") for g in gbp_found if g.get("name")}
            if len(names) > 1:
                gaps.append(f"{len(names)} different business names")
            self.add("PRES-01", "warn" if gaps else "pass",
                     f"{len(gbp_found)} profile(s) found. " + ("Gaps: " + "; ".join(gaps) + "." if gaps else "Complete and consistent."),
                     [f"{g.get('name')} · {g.get('address')} · {g.get('rating')}★ ({g.get('reviews')})" for g in gbp_found],
                     severity="high" if gaps else None)

        found = [s for s in pr.get("sources", []) if s.get("found")]
        phones, streets = known_phones(b), known_streets(b)
        mism = []
        for s in found:
            if s.get("mismatch"):  # recorded by hand during lookup; don't double count it
                mism.append(f"{s['source']}: {s['mismatch']}")
                continue
            if s.get("phone") and phones and digits(s["phone"]) not in phones:
                mism.append(f"{s['source']}: phone {s['phone']}")
            if s.get("address") and streets:
                a = norm_address(s["address"])
                if not any(st and st in a for st in streets):
                    mism.append(f"{s['source']}: address {s['address']}")
            if s.get("name") and norm_name(b["name"]) not in norm_name(s["name"]) and norm_name(s["name"]) not in norm_name(b["name"]) \
                    and not any(norm_name(a) in norm_name(s["name"]) for a in b.get("aliases", []) if a):
                mism.append(f"{s['source']}: name \"{s['name']}\"")
        hard = [m for m in mism if "phone" in m or "address" in m]
        names = {norm_name(s["name"]) for s in found if s.get("name")}
        if len(names) > 2:
            mism.append(f"{len(names)} different spellings of the business name across listings")
        self.add("PRES-02", "fail" if hard else ("warn" if mism else ("pass" if found else "unknown")),
                 f"{len(mism)} mismatch(es) across {len(found)} listings." if found else "No listings to compare.", mism,
                 severity="medium" if mism and not hard else None)

        rated_gbp = [g for g in gbp_found if g.get("rating") is not None]
        rated = rated_gbp or [s for s in found if s.get("rating") is not None]
        if not rated:
            self.add("PRES-03", "fail" if self.local else "unknown", "No ratings found on any listing.")
        else:
            total = sum(int(g.get("reviews") or 0) for g in rated)
            avg = round(sum(float(g["rating"]) * int(g.get("reviews") or 0) for g in rated) / total, 1) if total else float(rated[0]["rating"])
            per = round(total / len(rated))
            comp = pr.get("competitor_reviews") or []
            comp_avg = round(sum(x.get("reviews", 0) for x in comp) / len(comp)) if comp else None
            status = "fail" if avg < 4.0 else ("warn" if per < 25 or (comp_avg and per < comp_avg * 0.5) else "pass")
            where = f"{len(rated)} Google profiles" if len(rated) > 1 else rated[0]["source"]
            self.add("PRES-03", status, f"{where}: {avg}★ from {total} reviews" + (f" (about {per} per location)" if len(rated) > 1 else "")
                     + (f"; top local competitors average {comp_avg} reviews each." if comp_avg else "."),
                     [f"{x.get('name')}: {x.get('rating')}★ ({x.get('reviews')})" for x in comp], severity="high" if avg < 4.0 else None)

        core = ["apple maps", "bing places", "yelp", "facebook"] if self.local else ["linkedin", "crunchbase", "g2", "trustpilot"]
        have = " ".join(k for k, s in src.items() if s.get("found"))
        missing = [c for c in core if c.split()[0] not in have]
        missing += [s["source"] for s in pr.get("sources", []) if not s.get("found") and s["source"].lower() not in core and s.get("industry")]
        self.add("PRES-04", "pass" if not missing else ("warn" if len(missing) <= 2 else "fail"),
                 f"Missing from: {', '.join(missing)}." if missing else f"Listed on all core directories ({len(found)} listings found).", missing)

        socials = [s for s in found if s.get("kind") == "social" or s["source"].lower() in ("instagram", "facebook", "linkedin", "tiktok", "youtube", "x")]
        self.add("PRES-05", "pass" if len(socials) >= 2 else "warn", f"{len(socials)} social profile(s) found: " + ", ".join(s["source"] for s in socials))

        ments = pr.get("mentions", [])
        self.add("PRES-06", "pass" if len(ments) >= 3 else ("warn" if ments else "fail"),
                 f"{len(ments)} third-party mention(s) found (Reddit, roundups, press).", [f"{m.get('where')}: {m.get('url')}" for m in ments])

        idx = pr.get("index", {})
        if b.get("website"):
            for cid, key, eng in (("PRES-07", "google_site_results", "Google"), ("PRES-08", "bing_site_results", "Bing")):
                n = idx.get(key)
                if n is None:
                    self.add(cid, "unknown", f"{eng} site: search not run.")
                else:
                    self.add(cid, "pass" if n > 0 else "fail", f"{eng} site: search shows about {n} result(s).")

        wd = pr.get("wikidata") or {}
        self.add("PRES-09", "info", f"Wikidata: {wd.get('url')}" if wd.get("found") else "No Wikidata/Wikipedia entry (normal for most small businesses).")

    # ---- AI visibility ----
    def ai_checks(self):
        if not self.ai:
            for i in ("AI-01", "AI-02", "AI-03", "AI-04", "AI-05"):
                self.add(i, "unknown", "AI answers not collected yet (step 5).")
            return
        review = {(r["engine"], r["qid"]): r for r in (self.review or {}).get("answers", [])}
        rows = [effective(r, review) for r in self.ai["answers"]]
        unb = [r for r in rows if r["kind"] in UNBRANDED]
        hit = [r for r in unb if r["mentioned"]]
        rate = len(hit) / len(unb) if unb else 0
        self.add("AI-01", "pass" if rate >= 0.5 else ("warn" if rate >= 0.2 else "fail"),
                 f"Named in {len(hit)} of {len(unb)} unbranded answers ({round(rate * 100)}%).",
                 [f"{r['engine']} · {r['qid']}: {r['question'][:80]}" for r in unb if not r["mentioned"]],
                 severity="high" if 0.2 <= rate < 0.5 else None)

        per = defaultdict(lambda: [0, 0])
        for r in unb:
            per[r["engine"]][1] += 1
            per[r["engine"]][0] += 1 if r["mentioned"] else 0
        zero = [e for e, (h, n) in per.items() if n and h == 0]
        self.add("AI-02", "fail" if zero else "pass",
                 "; ".join(f"{e}: {h}/{n}" for e, (h, n) in per.items()) + (f". Never named by: {', '.join(zero)}." if zero else ""))

        rv = [review.get((r["engine"], r["qid"]), {}) for r in rows]
        wrong = [f"{x['engine']} · {x['qid']}: {'; '.join(x.get('errors', []))}" for x in rv if x.get("accuracy") in ("wrong", "partly wrong")]
        unknown_to = sorted({x["engine"] for x in rv if x.get("accuracy") == "doesn't know"})
        if not self.review:
            self.add("AI-03", "unknown", "ai_review.json not filled in yet.")
        else:
            bad = any(x.get("accuracy") == "wrong" for x in rv)
            self.add("AI-03", "fail" if bad else ("warn" if wrong or unknown_to else "pass"),
                     (f"{len(wrong)} answer(s) with factual errors about the business." if wrong else "No factual errors spotted.")
                     + (f" Asked directly, {', '.join(unknown_to)} said it had no information about the business." if unknown_to else ""), wrong,
                     severity="medium" if wrong and not bad else None)
            neg = [f"{x['engine']} · {x['qid']}" for x in rv if x.get("sentiment") == "negative"]
            self.add("AI-04", "warn" if neg else "pass", f"{len(neg)} answer(s) describe the business negatively." if neg else "No negative framing.", neg)

        cited = defaultdict(int)
        for r in rows:
            if r.get("domain_cited"):
                cited[r["engine"]] += 1
        engines = sorted({r["engine"] for r in rows})
        never = [e for e in engines if not cited[e]]
        if not self.business.get("website"):
            self.add("AI-05", "na", "No website to cite.")
        else:
            self.add("AI-05", "warn" if never else "pass",
                     "; ".join(f"{e}: cited in {cited[e]} answer(s)" for e in engines) + (f". Never cited by {', '.join(never)}." if never else ""))

    def run(self):
        if self.crawl and self.pages:
            self.seo()
            if self.local:
                self.local_seo()
            self.aeo()
            self.geo()
        else:
            self.add("SITE-00", "fail" if not self.business.get("website") else "unknown",
                     "No website." if not self.business.get("website") else "Website given but crawl.json missing; run crawl.py.")
        self.presence_checks()
        self.ai_checks()
        order = {"fail": 0, "warn": 1, "unknown": 2, "info": 3, "na": 4, "pass": 5}
        self.findings.sort(key=lambda f: (order[f["status"]], -SEVERITY_WEIGHT[f["severity"]], f["id"]))
        out = {"generated": today(), "business": self.business.get("name"), "website": self.business.get("website"),
               "has_website": bool(self.crawl and self.pages), "findings": self.findings}
        save_json(os.path.join(self.dir, "findings.json"), out)
        cnt = Counter(f["status"] for f in self.findings)
        print(f"findings.json: {len(self.findings)} checks — " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())))
        for f in self.findings:
            if f["status"] == "fail":
                print(f"  FAIL {f['id']} [{f['severity']}] {f['title']}: {f['evidence'][:110]}")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--checklist":
        print(registry_markdown())
    elif len(sys.argv) == 2:
        Audit(sys.argv[1]).run()
    else:
        sys.exit(__doc__)
