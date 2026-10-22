"""Crawl a live site and save everything the checks need.

    python3 crawl.py <url> --out <audit_dir> [--max-pages 50] [--render 4] [--no-cache]

Writes into <audit_dir>:
    crawl.json      site-level facts: https, robots.txt per AI bot, sitemaps, llms.txt,
                    bot user-agent tests, rendered-vs-raw word counts, page index
    pages.json      one facts record per crawled HTML page (see extract.py)
    pages/          raw HTML as a plain HTTP client (and most AI crawlers) receives it
    rendered/       the same key pages after JavaScript runs in headless Chrome
"""

import argparse
import collections
import os
import re
import sys
import urllib.parse
import uuid
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (AI_BOTS, BROWSER_UA, chrome_available, fetch, host_of, normalize_url,  # noqa: E402
                    render_dom, save_json, today, url_key)
from extract import link_stats, page_facts, visible_words  # noqa: E402

ASSET_EXT = re.compile(r"\.(jpe?g|png|gif|webp|avif|svg|ico|pdf|zip|gz|rar|css|js|json|xml|txt|mp4|mov|"
                       r"webm|mp3|wav|docx?|xlsx?|pptx?|csv|woff2?|ttf|eot)$", re.I)
KEY_PAGE_HINTS = ["about", "service", "contact", "pricing", "price", "faq", "menu", "product",
                  "location", "team", "book", "appointment", "shop"]
CHALLENGE_MARKERS = ["cf-chl", "just a moment...", "attention required", "captcha", "access denied",
                     "are you a robot", "verify you are human", "_incapsula_", "px-captcha"]


# ---------- robots.txt, with Google's semantics (longest matching rule wins, Allow wins ties) ----------

def parse_robots(text):
    groups, current, last_was_agent = [], None, False
    sitemaps, signals = [], []
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        field, value = (x.strip() for x in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if not last_was_agent:
                current = {"agents": [], "rules": []}
                groups.append(current)
            current["agents"].append(value.lower())
            last_was_agent = True
            continue
        last_was_agent = False
        if field in ("allow", "disallow") and current is not None:
            current["rules"].append((field, value))
        elif field == "sitemap":
            sitemaps.append(value)
        elif field == "content-signal":
            signals.append(value)
    return {"groups": groups, "sitemaps": sitemaps, "content_signals": signals}


def _rule_regex(path):
    pat = re.escape(path).replace(r"\*", ".*")
    if pat.endswith(r"\$"):
        pat = pat[:-2] + "$"
    return re.compile("^" + pat)


def robots_allows(parsed, token, path):
    """Return (allowed, matched_agent, matched_rule) for one user-agent token and URL path."""
    token_l = token.lower()
    chosen = [g for g in parsed["groups"] if token_l in g["agents"]]
    agent = token
    if not chosen:
        chosen = [g for g in parsed["groups"] if "*" in g["agents"]]
        agent = "*"
    if not chosen:
        return True, None, None
    rules = [r for g in chosen for r in g["rules"]]
    best = None
    for kind, value in rules:
        if kind == "disallow" and value == "":
            continue  # an empty Disallow allows everything
        if _rule_regex(value).match(path):
            length = len(value)
            if best is None or length > best[0] or (length == best[0] and kind == "allow"):
                best = (length, kind, value)
    if best is None:
        return True, agent, None
    return best[1] == "allow", agent, f"{best[1].title()}: {best[2]}"


# ---------- sitemaps ----------

def _strip_ns(tag):
    return tag.split("}", 1)[-1]


def read_sitemaps(candidates, cache, limit=2000):
    seen, urls, files = set(), [], []
    queue = list(candidates)
    while queue and len(files) < 15 and len(urls) < limit:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        r = fetch(sm, cache_dir=cache)
        entry = {"url": sm, "status": r["status"], "urls": 0, "error": r["error"]}
        files.append(entry)
        if r["status"] != 200 or not r["body"].lstrip().startswith("<"):
            continue
        try:
            root = ET.fromstring(r["body"].lstrip().encode("utf-8"))
        except ET.ParseError as e:
            entry["error"] = f"XML parse error: {e}"
            continue
        kind = _strip_ns(root.tag)
        entry["kind"] = kind
        for node in root:
            loc = lastmod = None
            for child in node:
                if _strip_ns(child.tag) == "loc":
                    loc = (child.text or "").strip()
                elif _strip_ns(child.tag) == "lastmod":
                    lastmod = (child.text or "").strip()
            if not loc:
                continue
            if kind == "sitemapindex":
                queue.append(loc)
            else:
                urls.append({"url": normalize_url(loc), "lastmod": lastmod})
                entry["urls"] += 1
    return files, urls[:limit]


# ---------- crawl ----------

def crawlable(url, host):
    p = urllib.parse.urlsplit(url)
    return (p.scheme in ("http", "https") and host_of(url) == host and not p.query
            and not ASSET_EXT.search(p.path) and not p.path.startswith("/cdn-cgi/"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-pages", type=int, default=50)
    ap.add_argument("--render", type=int, default=4, help="key pages to render in headless Chrome (0 to skip)")
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()

    out = args.out
    os.makedirs(os.path.join(out, "pages"), exist_ok=True)
    cache = None if args.no_cache else os.path.join(out, ".cache")

    start = args.url if "://" in args.url else "https://" + args.url
    print(f"Fetching {start}")
    home = fetch(start, cache_dir=cache)
    if home["error"] and start.startswith("https://"):
        home = fetch("http://" + start[8:], cache_dir=cache)
    if home["error"] or not home["status"]:
        sys.exit(f"Could not reach {start}: {home['error']}")
    base_parts = urllib.parse.urlsplit(home["final_url"])
    base = f"{base_parts.scheme}://{base_parts.netloc}"
    host = host_of(base)

    # HTTPS and the http -> https redirect
    plain = fetch(f"http://{base_parts.netloc}/", cache_dir=cache)
    https = {
        "final_scheme": base_parts.scheme,
        "http_redirects_to_https": bool(plain["final_url"].startswith("https://")),
        "http_redirect_chain": plain["redirects"],
        "home_redirect_chain": home["redirects"],
        "hsts": "strict-transport-security" in home["headers"],
    }

    # robots.txt
    rob = fetch(base + "/robots.txt", cache_dir=cache)
    robots_text = rob["body"] if rob["status"] == 200 and not rob["body"].lstrip().startswith("<") else ""
    parsed = parse_robots(robots_text)

    # sitemaps
    sm_candidates = parsed["sitemaps"] or [base + "/sitemap.xml", base + "/sitemap_index.xml", base + "/wp-sitemap.xml"]
    sm_files, sm_urls = read_sitemaps(sm_candidates, cache)
    sitemap_set = {url_key(u["url"]) for u in sm_urls}

    # llms.txt (a 200 that returns an HTML page is a soft 404, not a real file)
    llms = fetch(base + "/llms.txt", cache_dir=cache)
    llms_ok = llms["status"] == 200 and llms["body"].strip() and not llms["body"].lstrip()[:1] == "<"

    # soft-404 check
    missing = fetch(f"{base}/{uuid.uuid4().hex[:12]}-does-not-exist", cache_dir=None)

    # breadth-first crawl: homepage first, then its links, then whatever the sitemap adds
    queue = collections.deque([normalize_url(home["final_url"])])
    for u in sm_urls:
        if crawlable(u["url"], host):
            queue.append(u["url"])
    seen, pages, facts_all = set(), [], []
    parsed_keys = set()  # final URLs already parsed, so a redirect to a known page isn't counted twice
    inlinks = collections.defaultdict(set)
    while queue and len(pages) < args.max_pages:
        url = queue.popleft()
        if url_key(url) in seen or not crawlable(url, host):
            continue
        seen.add(url_key(url))
        r = fetch(url, cache_dir=cache)
        ctype = r["headers"].get("content-type", "")
        page = {"id": len(pages), "url": url, "final_url": normalize_url(r["final_url"]), "status": r["status"],
                "error": r["error"], "content_type": ctype, "redirects": r["redirects"],
                "x_robots_tag": r["headers"].get("x-robots-tag"), "last_modified": r["headers"].get("last-modified"),
                "bytes": len(r["body"].encode("utf-8")), "elapsed": r["elapsed"], "html_file": None}
        seen.add(url_key(r["final_url"]))
        final_key = url_key(r["final_url"])
        if r["redirects"] and final_key in parsed_keys:
            page["duplicate_of"] = page["final_url"]
        elif r["status"] == 200 and "html" in ctype.lower():
            parsed_keys.add(final_key)
            fname = f"pages/{page['id']:03d}.html"
            with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
                f.write(r["body"])
            page["html_file"] = fname
            facts = page_facts(r["body"], page["final_url"])
            facts.update({"id": page["id"], "status": r["status"], "x_robots_tag": page["x_robots_tag"]})
            facts_all.append(facts)
            for link in facts.get("internal_links", []):
                inlinks[url_key(link["url"])].add(page["final_url"])
                if url_key(link["url"]) not in seen and crawlable(link["url"], host):
                    # links on the first pages (mostly navigation) jump the queue
                    if len(pages) < 3:
                        queue.appendleft(link["url"])
                    else:
                        queue.append(link["url"])
        pages.append(page)
        print(f"  [{len(pages):>3}] {r['status']} {url}")

    link_stats(facts_all, [u["url"] for u in sm_urls])
    for p in pages:
        p["in_sitemap"] = url_key(p["url"]) in sitemap_set

    # internal links that were found but point at error pages
    status_by_url = {url_key(p["url"]): p["status"] for p in pages if not p["redirects"]}
    status_by_url.update({url_key(p["final_url"]): p["status"] for p in pages})
    broken_internal = []
    for target, sources in inlinks.items():
        st = status_by_url.get(target)
        if st and st >= 400:
            broken_internal.append({"url": target, "status": st, "linked_from": sorted(sources)[:5]})

    # a sample of outbound links; social sites that refuse bots are "unverifiable", not broken
    ext_seen, ext_results = set(), []
    for f in facts_all:
        for link in f.get("external_links", []):
            if link["url"] in ext_seen or len(ext_seen) >= 40:
                continue
            ext_seen.add(link["url"])
            r = fetch(link["url"], method="HEAD", delay=0.2, timeout=12)
            if r["status"] in (403, 405, 400) or r["error"]:
                r = fetch(link["url"], delay=0.2, timeout=12, max_bytes=20000)
            ext_results.append({"url": link["url"], "status": r["status"], "error": r["error"], "on": f["url"]})

    # key pages: home plus pages whose URL says about/services/contact/pricing/faq...
    key = [facts_all[0]["url"]] if facts_all else []
    for hint in KEY_PAGE_HINTS:
        for f in facts_all:
            if hint in f["url"].lower() and f["url"] not in key:
                key.append(f["url"])
                break
    for f in sorted(facts_all, key=lambda x: -x.get("inlinks", 0)):
        if len(key) >= 6:
            break
        if f["url"] not in key:
            key.append(f["url"])

    # robots.txt verdict per AI bot, for the homepage and every key page
    bots = []
    for b in AI_BOTS:
        res = {"token": b["token"], "vendor": b["vendor"], "kind": b["kind"], "severity": b["severity"],
               "blocked_paths": []}
        for u in key:
            path = urllib.parse.urlsplit(u).path or "/"
            ok, agent, rule = robots_allows(parsed, b["token"], path)
            if not ok:
                res["blocked_paths"].append({"path": path, "group": agent, "rule": rule})
        res["allowed_home"] = not any(x["path"] == "/" for x in res["blocked_paths"])
        bots.append(res)

    # fetch the homepage as each bot; a refusal the browser doesn't get points at a firewall rule
    home_words = facts_all[0]["words"] if facts_all else 0
    print("Testing bot user-agents")
    for res in bots:
        b = next(x for x in AI_BOTS if x["token"] == res["token"])
        if not b["ua"]:
            continue
        r = fetch(base + "/", ua=b["ua"], cache_dir=None, delay=0.4)
        body = r["body"].lower()[:20000]
        challenge = any(m in body for m in CHALLENGE_MARKERS) and not any(
            m in (home["body"] or "").lower()[:20000] for m in CHALLENGE_MARKERS)
        words = visible_words(r["body"]) if r["status"] == 200 else 0
        res["ua_test"] = {"status": r["status"], "error": r["error"], "challenge": challenge, "words": words,
                          "suspect": bool(r["error"] or (r["status"] or 0) >= 400 or challenge
                                          or (home_words > 100 and words < home_words * 0.3))}

    # Firewalls that verify bots by IP refuse our fake Googlebot and Bingbot too, which says
    # nothing about the real ones. Only a selective refusal (search engines let in, AI bots
    # turned away) points at an AI-blocking rule.
    tested = [b for b in bots if "ua_test" in b]
    control = [b for b in tested if b["token"] in ("Googlebot", "Bingbot")]
    if any(b["ua_test"]["suspect"] for b in control):
        ua_mode = "inconclusive"
        for b in tested:
            b["ua_test"]["suspect"] = False
    elif any(b["ua_test"]["suspect"] for b in tested):
        ua_mode = "selective"
    else:
        ua_mode = "clean"

    # what a crawler that doesn't run JavaScript sees, next to what a browser sees
    render = []
    if args.render and chrome_available():
        os.makedirs(os.path.join(out, "rendered"), exist_ok=True)
        print("Rendering key pages in headless Chrome")
        for u in key[:args.render]:
            f = next((x for x in facts_all if x["url"] == u), None)
            dom = render_dom(u)
            if not dom:
                render.append({"url": u, "error": "render failed"})
                continue
            fname = f"rendered/{f['id']:03d}.html"
            with open(os.path.join(out, fname), "w", encoding="utf-8") as fh:
                fh.write(dom)
            rf = page_facts(dom, u)
            raw_w, ren_w = f["words"], rf["words"]
            render.append({"url": u, "file": fname, "raw_words": raw_w, "rendered_words": ren_w,
                           "raw_ratio": round(raw_w / ren_w, 2) if ren_w else None,
                           "rendered_h1": rf["h1"], "raw_h1": f["h1"],
                           "rendered_schema_types": sorted({t for e in rf["schema"] for t in e["types"]}),
                           "raw_schema_types": sorted({t for e in f["schema"] for t in e["types"]})})
    elif args.render:
        render.append({"error": "Google Chrome not found; rendered comparison skipped"})

    crawl = {
        "crawled_at": today(), "start_url": start, "base": base, "host": host,
        "home_status": home["status"], "home_headers": {k: v for k, v in home["headers"].items()
                                                         if k in ("server", "x-powered-by", "cf-ray", "x-vercel-id",
                                                                  "x-served-by", "content-type", "cache-control")},
        "https": https,
        "robots": {"status": rob["status"], "present": bool(robots_text), "text": robots_text[:6000],
                   "sitemaps": parsed["sitemaps"], "content_signals": parsed["content_signals"],
                   "groups": [{"agents": g["agents"], "rules": len(g["rules"])} for g in parsed["groups"]]},
        "sitemaps": {"files": sm_files, "url_count": len(sm_urls), "urls": sm_urls[:500]},
        "llms_txt": {"status": llms["status"], "present": bool(llms_ok), "bytes": len(llms["body"]) if llms_ok else 0,
                     "head": llms["body"][:500] if llms_ok else None},
        "soft_404": {"status": missing["status"], "ok": missing["status"] in (404, 410)},
        "key_pages": key, "bots": bots, "ua_test_mode": ua_mode, "render": render,
        "broken_internal": broken_internal,
        "external_links": ext_results,
        "pages": pages,
        "limits": {"max_pages": args.max_pages, "hit_limit": len(pages) >= args.max_pages},
    }
    save_json(os.path.join(out, "crawl.json"), crawl)
    save_json(os.path.join(out, "pages.json"), facts_all)
    blocked = [b["token"] for b in bots if not b["allowed_home"]]
    print(f"\nDone: {len(pages)} pages, {len(sm_urls)} sitemap URLs, robots.txt {'found' if robots_text else 'missing'}, "
          f"llms.txt {'found' if llms_ok else 'missing'}")
    print(f"Bots blocked at /: {', '.join(blocked) or 'none'}")


if __name__ == "__main__":
    main()
