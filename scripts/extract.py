"""Turn saved HTML into per-page facts the checks can reason about.

Usually imported by crawl.py. Run it directly to rebuild pages.json from the HTML already
saved in an audit folder, without crawling again:

    python3 extract.py <audit_dir>
"""

import hashlib
import json
import os
import re
import sys
import urllib.parse
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import host_of, load_json, normalize_url, save_json, url_key  # noqa: E402

SKIP = {"script", "style", "noscript", "svg", "template"}
BLOCK = {"p", "div", "li", "section", "article", "td", "th", "dd", "dt", "blockquote", "header",
         "footer", "main", "aside", "nav", "ul", "ol", "table", "tr", "form", "br", "figure",
         "figcaption", "summary", "details", "address"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
# A heading counts as a question if it ends in "?" or has real question grammar. "Why choose us"
# and "How we can help" are marketing headings, not questions a customer types.
QUESTION_START = re.compile(
    r"^(what|how|why|when|where|who|which|whats|what's)\s+(is|are|was|were|do|does|did|can|could|should|will|"
    r"would|to|much|many|long|often|happens|causes|kind|type|types|makes)\b"
    r"|^(can|could|do|does|did|is|are|should|will|would|how's)\s+(i|you|we|my|your|a|an|the|it|they|there|this)\b", re.I)

SOCIAL = {
    "facebook.com": "Facebook", "instagram.com": "Instagram", "linkedin.com": "LinkedIn",
    "x.com": "X", "twitter.com": "X", "youtube.com": "YouTube", "tiktok.com": "TikTok",
    "pinterest.com": "Pinterest", "threads.net": "Threads", "nextdoor.com": "Nextdoor",
}
REVIEW_SITES = {
    "yelp.com": "Yelp", "tripadvisor.com": "Tripadvisor", "trustpilot.com": "Trustpilot",
    "bbb.org": "BBB", "houzz.com": "Houzz", "angi.com": "Angi", "thumbtack.com": "Thumbtack",
    "g.page": "Google Business Profile", "maps.app.goo.gl": "Google Maps",
    "goo.gl": "Google Maps", "zocdoc.com": "Zocdoc", "healthgrades.com": "Healthgrades",
    "avvo.com": "Avvo", "opentable.com": "OpenTable", "g2.com": "G2", "capterra.com": "Capterra",
}

LOCAL_TYPE_HINTS = ("LocalBusiness", "Store", "Restaurant", "Dentist", "Physician", "Clinic",
                    "Attorney", "LegalService", "Plumber", "Electrician", "Contractor", "Salon",
                    "Spa", "Hotel", "AutoRepair", "Agency", "Bakery", "Cafe", "Bar", "Gym",
                    "HealthClub", "MedicalBusiness", "HomeAndConstructionBusiness", "RealEstate",
                    "Accounting", "FinancialService", "ProfessionalService", "Locksmith",
                    "MovingCompany", "RoofingContractor", "HVACBusiness", "Veterinary",
                    "ChildCare", "School", "Optician", "Pharmacy", "BeautySalon", "NailSalon",
                    "HairSalon", "DaySpa", "Florist", "PetStore", "Winery", "Brewery")

PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
HOURS_RE = re.compile(
    r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?\b[^.]{0,40}?\b\d{1,2}(:\d{2})?\s?(am|pm|a\.m\.|p\.m\.)"
    r"|\bopen 24 hours\b|\b\d{1,2}(:\d{2})?\s?(am|pm)\s?[-–to]+\s?\d{1,2}(:\d{2})?\s?(am|pm)\b", re.I)
PRICE_RE = re.compile(r"[$£€₹]\s?\d|\b\d+\s?(usd|dollars)\b|\bstarting at\b|\bfrom \$|\bper hour\b", re.I)
AREA_RE = re.compile(r"\b(serving|service areas?|we serve|proudly serving|located in|based in)\b", re.I)
FOUNDED_RE = re.compile(r"\b(since|founded|established|est\.|in business since)\s*(in\s*)?(19|20)\d{2}", re.I)
STAT_RE = re.compile(
    r"\b\d+(\.\d+)?\s?%|\b\d{1,3}(,\d{3})+\+?|\b\d{2,}\+?\s(customers|clients|years|projects|reviews|homes|"
    r"patients|students|members|installs|jobs|cases|users|orders)\b", re.I)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = None
        self.title = None
        self._in_title = False
        self.meta = {}
        self.link_rels = []
        self.jsonld_raw = []
        self._jsonld = None
        self.images = []
        self.anchors = []
        self._anchor = None
        self.iframes = []
        self.times = []
        self.itemtypes = []
        self.counts = {"ul": 0, "ol": 0, "table": 0, "form": 0, "nosnippet": 0, "faq_like": 0}
        self._skip = 0
        self._heading = None
        self.blocks = []  # ordered: {"kind": "h"|"t", "level": n, "text": str}
        self._buf = []

    # text is gathered into a buffer and flushed as a block whenever a block element opens or closes
    def _flush(self):
        text = " ".join(" ".join(self._buf).split())
        self._buf = []
        if text:
            self.blocks.append({"kind": "t", "text": text})

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"]
        if "data-nosnippet" in a:
            self.counts["nosnippet"] += 1
        if a.get("itemtype"):
            self.itemtypes.append(a["itemtype"].rsplit("/", 1)[-1])
        cls = (a.get("class", "") + " " + a.get("id", "")).lower()
        if "faq" in cls:
            self.counts["faq_like"] += 1

        if tag == "title" and self.title is None:
            self._in_title = True
            self.title = ""
            return
        if tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("http-equiv") or "").lower()
            if key:
                self.meta.setdefault(key, a.get("content", ""))
            if a.get("charset"):
                self.meta.setdefault("charset", a["charset"])
            return
        if tag == "link":
            self.link_rels.append({"rel": a.get("rel", "").lower(), "href": a.get("href", ""),
                                   "hreflang": a.get("hreflang"), "type": a.get("type")})
            return
        if tag == "script":
            if "ld+json" in a.get("type", "").lower():
                self._jsonld = []
            self._skip += 1
            return
        if tag in SKIP:
            self._skip += 1
            return
        if self._skip:
            return
        if tag == "img":
            self.images.append({"src": a.get("src") or a.get("data-src", ""),
                                "alt": a.get("alt") if "alt" in a else None})
        elif tag == "iframe":
            self.iframes.append(a.get("src", ""))
        elif tag == "time" and a.get("datetime"):
            self.times.append(a["datetime"])
        elif tag == "a":
            self._anchor = {"href": a.get("href", ""), "rel": a.get("rel", "").lower(), "text": []}
        if tag in ("ul", "ol", "table", "form"):
            self.counts[tag] += 1
        if tag in HEADINGS:
            self._flush()
            self._heading = {"level": int(tag[1]), "text": []}
        elif tag in BLOCK:
            self._flush()

    def handle_endtag(self, tag):
        if tag == "title" and self._in_title:
            self._in_title = False
            return
        if tag == "script":
            if self._jsonld is not None:
                self.jsonld_raw.append("".join(self._jsonld))
                self._jsonld = None
            self._skip = max(0, self._skip - 1)
            return
        if tag in SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag == "a" and self._anchor is not None:
            self._anchor["text"] = " ".join(" ".join(self._anchor["text"]).split())
            self.anchors.append(self._anchor)
            self._anchor = None
        if tag in HEADINGS and self._heading is not None:
            text = " ".join(" ".join(self._heading["text"]).split())
            if text:
                self.blocks.append({"kind": "h", "level": self._heading["level"], "text": text})
            self._heading = None
            self._buf = []
        elif tag in BLOCK:
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._jsonld is not None:
            self._jsonld.append(data)
            return
        if self._skip:
            return
        if self._heading is not None:
            self._heading["text"].append(data)
        else:
            self._buf.append(data)
        if self._anchor is not None:
            self._anchor["text"].append(data)

    def close(self):
        super().close()
        self._flush()


def _walk_jsonld(node, out):
    if isinstance(node, list):
        for n in node:
            _walk_jsonld(n, out)
    elif isinstance(node, dict):
        if "@graph" in node:
            _walk_jsonld(node["@graph"], out)
        if "@type" in node:
            out.append(node)
        for k, v in node.items():
            if k != "@graph" and isinstance(v, (dict, list)):
                _walk_jsonld(v, out)


def _as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _text_of(v):
    if isinstance(v, dict):
        return " ".join(str(x) for k, x in v.items() if not k.startswith("@") and isinstance(x, (str, int)))
    if isinstance(v, list):
        return " ".join(_text_of(x) for x in v)
    return str(v) if v is not None else ""


def summarize_schema(raw_blocks):
    """Parse JSON-LD blocks into a compact list of entities, plus any parse errors."""
    nodes, errors = [], []
    for raw in raw_blocks:
        raw = raw.strip()
        if not raw:
            continue
        try:
            _walk_jsonld(json.loads(raw), nodes)
        except json.JSONDecodeError as e:
            errors.append(f"Invalid JSON-LD: {e.msg} at char {e.pos}")
    entities = []
    for n in nodes:
        types = [str(t) for t in _as_list(n.get("@type"))]
        ent = {"types": types, "name": n.get("name") if isinstance(n.get("name"), str) else None}
        if n.get("telephone"):
            ent["telephone"] = str(n["telephone"])
        if n.get("address"):
            ent["address"] = _text_of(n["address"])
        if n.get("sameAs"):
            ent["sameAs"] = [s for s in _as_list(n["sameAs"]) if isinstance(s, str)]
        if n.get("openingHours") or n.get("openingHoursSpecification"):
            ent["has_hours"] = True
        if n.get("logo"):
            ent["has_logo"] = True
        if n.get("geo"):
            ent["has_geo"] = True
        if n.get("aggregateRating"):
            ent["has_rating"] = True
        if n.get("url"):
            ent["url"] = n["url"] if isinstance(n["url"], str) else None
        if n.get("author"):
            ent["author"] = _text_of(n["author"])[:120]
        for k in ("datePublished", "dateModified", "foundingDate"):
            if n.get(k):
                ent[k] = str(n[k])
        if "FAQPage" in types:
            qs = [q.get("name") for q in _as_list(n.get("mainEntity")) if isinstance(q, dict)]
            ent["questions"] = [q for q in qs if q]
        entities.append(ent)
    return entities, errors


def is_local_type(types):
    return any(any(h.lower() in t.lower() for h in LOCAL_TYPE_HINTS) for t in types)


AUX_START = re.compile(r"^(is|are|does|do|can|should|will|would)\s", re.I)


def is_question(text):
    t = text.strip()
    return t.endswith("?") or bool(QUESTION_START.match(t)) or (bool(AUX_START.match(t)) and len(t.split()) >= 4)


def question_answers(blocks):
    """For each question heading, measure the text that follows it (the answer an engine would lift)."""
    out = []
    for i, b in enumerate(blocks):
        if b["kind"] != "h" or not is_question(b["text"]):
            continue
        first, section_words = None, 0
        for nb in blocks[i + 1:]:
            if nb["kind"] == "h":
                break
            n = len(nb["text"].split())
            if first is None and n >= 5:
                first = nb["text"]
            section_words += n
        out.append({"question": b["text"][:200],
                    "first_answer_words": len(first.split()) if first else 0,
                    "first_answer": (first or "")[:400],
                    "section_words": section_words})
    return out


def page_facts(html, url):
    p = PageParser()
    try:
        p.feed(html or "")
        p.close()
    except Exception as e:  # malformed HTML should never stop an audit
        return {"url": url, "parse_error": str(e)}

    site = host_of(url)
    text = " ".join(b["text"] for b in p.blocks)
    words = len(re.findall(r"\b[\w'-]+\b", text))
    headings = [{"level": b["level"], "text": b["text"][:200]} for b in p.blocks if b["kind"] == "h"]

    internal, external = [], []
    for a in p.anchors:
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "sms:", "data:")):
            continue
        absu = urllib.parse.urljoin(url, href)
        if not absu.startswith("http"):
            continue
        item = {"url": normalize_url(absu), "text": a["text"][:100], "nofollow": "nofollow" in a["rel"]}
        (internal if host_of(absu) == site else external).append(item)

    tel_links = [a["href"][4:] for a in p.anchors if a["href"].lower().startswith("tel:")]
    all_hrefs = [urllib.parse.urljoin(url, a["href"]) for a in p.anchors] + p.iframes
    socials, reviews = {}, {}
    for h in all_hrefs:
        dom = host_of(h)
        for d, label in SOCIAL.items():
            if dom == d or dom.endswith("." + d):
                socials.setdefault(label, h)
        for d, label in REVIEW_SITES.items():
            if dom == d or dom.endswith("." + d):
                reviews.setdefault(label, h)
        if ("google." in dom and "/maps" in h) or dom.startswith("maps.google"):
            reviews.setdefault("Google Maps", h)

    canon = [l["href"] for l in p.link_rels if "canonical" in l["rel"].split()]
    hreflang = [l["hreflang"] for l in p.link_rels if l["hreflang"]]
    entities, schema_errors = summarize_schema(p.jsonld_raw)
    imgs_missing_alt = sum(1 for i in p.images if i["alt"] is None)
    robots_meta = ", ".join(v for k, v in p.meta.items() if k in ("robots", "googlebot")).lower()

    return {
        "url": url,
        "lang": p.lang,
        "title": " ".join((p.title or "").split()) or None,
        "meta_description": p.meta.get("description"),
        "robots_meta": robots_meta or None,
        "viewport": p.meta.get("viewport"),
        "canonical": urllib.parse.urljoin(url, canon[0]) if canon else None,
        "hreflang": hreflang,
        "og": {k: v for k, v in p.meta.items() if k.startswith("og:")},
        "twitter_card": p.meta.get("twitter:card"),
        "author_meta": p.meta.get("author"),
        "published": p.meta.get("article:published_time"),
        "modified": p.meta.get("article:modified_time") or p.meta.get("og:updated_time"),
        "time_tags": p.times[:10],
        "headings": headings,
        "h1": [h["text"] for h in headings if h["level"] == 1],
        "words": words,
        "text_hash": hashlib.sha1(text.lower().encode()).hexdigest() if words > 50 else None,
        "questions": question_answers(p.blocks),
        "lists": p.counts["ul"] + p.counts["ol"],
        "ordered_lists": p.counts["ol"],
        "tables": p.counts["table"],
        "forms": p.counts["form"],
        "faq_like_elements": p.counts["faq_like"],
        "nosnippet_elements": p.counts["nosnippet"],
        "images": len(p.images),
        "images_missing_alt": imgs_missing_alt,
        "internal_links": internal,
        "external_links": external,
        "schema": entities,
        "schema_errors": schema_errors,
        "microdata_types": sorted(set(p.itemtypes)),
        "tel_links": tel_links,
        "phones_in_text": sorted(set(m.group(0).strip() for m in PHONE_RE.finditer(text)))[:5],
        "has_hours_text": bool(HOURS_RE.search(text)),
        "has_price_text": bool(PRICE_RE.search(text)),
        "has_area_text": bool(AREA_RE.search(text)),
        "founded_text": (FOUNDED_RE.search(text).group(0) if FOUNDED_RE.search(text) else None),
        "stats_count": len(STAT_RE.findall(text)),
        "map_embed": any("google." in s and "map" in s for s in p.iframes),
        "socials": socials,
        "review_links": reviews,
        "text_sample": text[:600],
    }


def visible_words(html):
    p = PageParser()
    try:
        p.feed(html or "")
        p.close()
    except Exception:
        return 0
    return len(re.findall(r"\b[\w'-]+\b", " ".join(b["text"] for b in p.blocks)))


def link_stats(facts_all, sitemap_urls):
    """Inbound internal links per page and sitemap membership, keyed so /page and /page/ match."""
    sitemap = {url_key(u) for u in sitemap_urls}
    inlinks = {}
    for f in facts_all:
        for link in f.get("internal_links", []):
            inlinks.setdefault(url_key(link["url"]), set()).add(f["url"])
    for f in facts_all:
        f["inlinks"] = len(inlinks.get(url_key(f["url"]), set()) - {f["url"]})
        f["in_sitemap"] = url_key(f["url"]) in sitemap
    return inlinks


def rebuild(audit_dir):
    crawl = load_json(os.path.join(audit_dir, "crawl.json"))
    if not crawl:
        sys.exit(f"No crawl.json in {audit_dir}. Run crawl.py first.")
    pages = []
    for page in crawl["pages"]:
        if not page.get("html_file"):
            continue
        with open(os.path.join(audit_dir, page["html_file"]), encoding="utf-8") as f:
            facts = page_facts(f.read(), page["final_url"])
        facts.update({"id": page["id"], "status": page["status"], "x_robots_tag": page.get("x_robots_tag")})
        pages.append(facts)
    link_stats(pages, [u["url"] for u in crawl["sitemaps"]["urls"]])
    save_json(os.path.join(audit_dir, "pages.json"), pages)
    print(f"pages.json: {len(pages)} pages")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    rebuild(sys.argv[1])
