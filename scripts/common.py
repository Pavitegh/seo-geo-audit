"""Shared helpers for the seo-geo-audit scripts. Python standard library only."""

import gzip
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import date

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)

# Keep in sync with references/ai-crawlers.md. `kind` decides how a block is scored:
# search and fetch blocks hurt visibility, training blocks are the owner's choice.
AI_BOTS = [
    {"token": "OAI-SearchBot", "vendor": "OpenAI", "kind": "search", "severity": "critical",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.3; +https://openai.com/searchbot"},
    {"token": "ChatGPT-User", "vendor": "OpenAI", "kind": "fetch", "severity": "high",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot"},
    {"token": "GPTBot", "vendor": "OpenAI", "kind": "training", "severity": "info",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.3; +https://openai.com/gptbot"},
    {"token": "Claude-SearchBot", "vendor": "Anthropic", "kind": "search", "severity": "critical",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; Claude-SearchBot/1.0; +Claude-SearchBot@anthropic.com"},
    {"token": "Claude-User", "vendor": "Anthropic", "kind": "fetch", "severity": "high",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; Claude-User/1.0; +Claude-User@anthropic.com"},
    {"token": "ClaudeBot", "vendor": "Anthropic", "kind": "training", "severity": "info",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ClaudeBot/1.0; +claudebot@anthropic.com"},
    {"token": "Googlebot", "vendor": "Google", "kind": "search", "severity": "critical",
     "ua": "Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X Build/MMB29P) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"},
    {"token": "Google-Extended", "vendor": "Google", "kind": "grounding", "severity": "medium", "ua": None},
    {"token": "PerplexityBot", "vendor": "Perplexity", "kind": "search", "severity": "high",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot"},
    {"token": "Perplexity-User", "vendor": "Perplexity", "kind": "fetch", "severity": "medium",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; Perplexity-User/1.0; +https://perplexity.ai/perplexity-user"},
    {"token": "Bingbot", "vendor": "Microsoft", "kind": "search", "severity": "critical",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm) Chrome/141.0.0.0 Safari/537.36"},
    {"token": "Applebot", "vendor": "Apple", "kind": "search", "severity": "medium",
     "ua": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/13.1.1 Safari/605.1.15 (Applebot/0.1; +http://www.apple.com/go/applebot)"},
    {"token": "Applebot-Extended", "vendor": "Apple", "kind": "training", "severity": "info", "ua": None},
    {"token": "meta-externalagent", "vendor": "Meta", "kind": "training", "severity": "info", "ua": None},
    {"token": "meta-externalfetcher", "vendor": "Meta", "kind": "fetch", "severity": "low", "ua": None},
    {"token": "CCBot", "vendor": "Common Crawl", "kind": "training", "severity": "info", "ua": None},
    {"token": "DuckAssistBot", "vendor": "DuckDuckGo", "kind": "fetch", "severity": "low", "ua": None},
    {"token": "Amazonbot", "vendor": "Amazon", "kind": "search", "severity": "low", "ua": None},
]

def find_chrome():
    """Google Chrome or Chromium for rendering and PDFs. Set CHROME_PATH to use a specific binary."""
    env = os.environ.get("CHROME_PATH")
    if env and os.path.exists(env):
        return env
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return ""


CHROME = find_chrome()

_last_hit = {}
_ssl_ctx = ssl.create_default_context()


def today():
    return date.today().isoformat()


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:60] or "business"


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def host_of(url):
    h = urllib.parse.urlsplit(url).hostname or ""
    return h[4:] if h.startswith("www.") else h


def same_site(url, host):
    return host_of(url) == host


def normalize_url(url):
    """Drop the fragment and lowercase the host, but keep the path exactly as linked:
    fetching /page when the site uses /page/ would invent a redirect that isn't there."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", parts.query, ""))


def url_key(url):
    """Identity of a page for de-duplication: ignores scheme, www and a trailing slash."""
    parts = urllib.parse.urlsplit(url)
    path = (parts.path or "/").rstrip("/") or "/"
    return host_of(url) + path + ("?" + parts.query if parts.query else "")


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        self.chain = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.chain.append({"from": req.full_url, "to": newurl, "status": code})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _decode(raw, encoding_header, content_type):
    enc = (encoding_header or "").lower()
    try:
        if enc == "gzip":
            raw = gzip.decompress(raw)
        elif enc == "deflate":
            raw = zlib.decompress(raw)
    except (OSError, zlib.error):
        pass
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    charset = m.group(1) if m else "utf-8"
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def fetch(url, ua=BROWSER_UA, timeout=25, cache_dir=None, method="GET", delay=0.6, max_bytes=5_000_000):
    """Fetch a URL and return a dict. Never raises; errors land in result['error'].

    A small per-host delay keeps the crawl polite. With cache_dir set, GET results are
    stored on disk so a rerun of the same audit doesn't hit the site again.
    """
    key = hashlib.sha1(f"{method} {ua} {url}".encode()).hexdigest()
    if cache_dir and method == "GET":
        cached = load_json(os.path.join(cache_dir, key + ".json"))
        if cached is not None:
            return cached

    host = urllib.parse.urlsplit(url).hostname
    wait = delay - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()

    redirects = _Redirects()
    opener = urllib.request.build_opener(redirects, urllib.request.HTTPSHandler(context=_ssl_ctx))
    req = urllib.request.Request(url, method=method, headers={
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
    })
    started = time.time()
    result = {"url": url, "final_url": url, "status": None, "headers": {}, "body": "",
              "redirects": [], "elapsed": None, "error": None}
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes) if method == "GET" else b""
            result["status"] = resp.status
            result["final_url"] = resp.geturl()
            result["headers"] = {k.lower(): v for k, v in resp.headers.items()}
            result["body"] = _decode(raw, resp.headers.get("Content-Encoding"), resp.headers.get("Content-Type"))
    except urllib.error.HTTPError as e:
        result["status"] = e.code
        result["final_url"] = e.geturl() or url
        result["headers"] = {k.lower(): v for k, v in (e.headers or {}).items()}
        try:
            result["body"] = _decode(e.read(max_bytes), e.headers.get("Content-Encoding"), e.headers.get("Content-Type"))
        except Exception:
            pass
    except Exception as e:  # DNS, TLS, timeout, connection reset
        result["error"] = f"{type(e).__name__}: {e}"
    result["redirects"] = redirects.chain
    result["elapsed"] = round(time.time() - started, 2)

    if cache_dir and method == "GET" and result["error"] is None:
        save_json(os.path.join(cache_dir, key + ".json"), result)
    return result


def chrome_available():
    return bool(CHROME) and os.path.exists(CHROME)


def render_dom(url, timeout=45):
    """Return the DOM after JavaScript runs, using headless Chrome. None if unavailable."""
    if not chrome_available():
        return None
    with tempfile.TemporaryDirectory() as profile:
        cmd = [CHROME, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               f"--user-data-dir={profile}", f"--user-agent={BROWSER_UA}",
               "--virtual-time-budget=8000", "--dump-dom", url]
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=timeout)
            return out.stdout.decode("utf-8", errors="replace") or None
        except subprocess.TimeoutExpired:
            return None


def html_to_pdf(html_path, pdf_path, timeout=90):
    if not chrome_available():
        raise RuntimeError("Google Chrome or Chromium not found; install one or set CHROME_PATH")
    with tempfile.TemporaryDirectory() as profile:
        cmd = [CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
               "--no-pdf-header-footer", "--virtual-time-budget=5000",
               f"--print-to-pdf={os.path.abspath(pdf_path)}", "file://" + os.path.abspath(html_path)]
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    if not os.path.exists(pdf_path):
        raise RuntimeError("Chrome did not produce a PDF")
    return pdf_path


def digits(phone):
    """Last 10 digits of a phone number, for comparing listings. Extensions are dropped."""
    d = re.split(r"(?i)\s*(?:ext\.?|extension|x|#)\s*\d+\s*$", (phone or "").strip())[0]
    d = re.sub(r"\D", "", d)
    return d[-10:] if len(d) >= 10 else d


ADDRESS_ABBR = {
    "street": "st", "avenue": "ave", "road": "rd", "boulevard": "blvd", "drive": "dr", "suite": "ste",
    "lane": "ln", "court": "ct", "place": "pl", "highway": "hwy", "parkway": "pkwy", "north": "n",
    "south": "s", "east": "e", "west": "w", "unit": "ste", "#": "ste",
}


def norm_address(addr):
    words = re.sub(r"[^\w#\s]", " ", (addr or "").lower()).split()
    return " ".join(ADDRESS_ABBR.get(w, w) for w in words)


def norm_name(name):
    s = re.sub(r"[^\w\s&]", " ", (name or "").lower())
    s = re.sub(r"\b(llc|inc|ltd|co|corp|the|pllc|pc)\b", " ", s)
    return " ".join(s.split())


def known_phones(business):
    """Every phone the business uses: the main one plus each location's."""
    vals = [business.get("phone")] + [l.get("phone") for l in business.get("locations", [])]
    return sorted({digits(v) for v in vals if v and len(digits(v)) >= 7})


def known_streets(business):
    """Normalised street lines (the part before the first comma) for every location."""
    vals = [business.get("address")] + [l.get("address") for l in business.get("locations", [])]
    return sorted({norm_address(v.split(",")[0]) for v in vals if v})
