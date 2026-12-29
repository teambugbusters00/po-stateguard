"""Read-only Google News RSS discovery: no AI calls, extraction or publication."""
import re
import time
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

CATEGORIES = {"All agriculture": "", "Markets": "mandi price", "Weather": "weather rainfall",
              "Policy": "agriculture government policy", "Technology": "farming technology",
              "Crops": "crop farming", "Events": "agriculture event"}
LANGUAGES = {"English": ("en-IN", "IN:en"), "Hindi": ("hi", "IN:hi")}
HOST = "news.google.com"
class ResearchUnavailable(Exception):
    pass
class ResearchLimit(Exception):
    pass
class NewsRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlparse(newurl)
        if p.scheme != "https" or p.hostname != HOST or p.username or p.password or p.port:
            raise ResearchUnavailable("News source redirected outside its expected host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def validate(payload):
    topic = payload.get("topic", "")
    category = payload.get("category", "All agriculture")
    days = payload.get("days", "7")
    language = payload.get("language", "English")
    if not isinstance(topic, str) or not 3 <= len(topic.strip()) <= 100 or not all(c.isalnum() or c in " -,'’&()." for c in topic.strip()):
        raise ValueError("Enter a public news topic of 3–100 characters (letters, numbers and common punctuation).")
    if category not in CATEGORIES or language not in LANGUAGES or days not in ("1", "7", "30"):
        raise ValueError("Invalid news filter")
    return topic.strip(), category, days, language

def links(topic, category, days, language):
    extra = CATEGORIES[category] or ("कृषि" if language == "Hindi" else "agriculture")
    query = f"{topic} {extra} when:{days}d"
    hl, ceid = LANGUAGES[language]
    args = urlencode(dict(q=query, hl=hl, gl="IN", ceid=ceid))
    return "https://news.google.com/rss/search?" + args, "https://news.google.com/search?" + args, "https://www.google.com/search?" + urlencode(dict(q=topic+" "+extra, tbs={"1":"qdr:d","7":"qdr:w","30":"qdr:m"}[days], hl=hl))

def clean(s, maxlen):
    return re.sub(r"\s+", " ", s or "").strip()[:maxlen]

def safe_url(value):
    try:
        p = urlparse(value)
        return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password and not p.port
    except (ValueError, TypeError):
        return False

def parse_feed(raw, days, now=None):
    now = now or datetime.now(timezone.utc)
    root = ET.fromstring(raw)
    if root.tag != "rss":
        raise ResearchUnavailable("Unexpected news feed response")
    results, seen = [], set()
    for item in root.findall("./channel/item"):
        source = item.find("source")
        title = clean(item.findtext("title"), 500)
        url = (item.findtext("link") or "").strip()
        source_url = (source.get("url") or "").strip() if source is not None else ""
        publisher = clean(source.text, 120) if source is not None else ""
        if not title or not publisher or not safe_url(url) or urlparse(url).hostname != HOST or not safe_url(source_url) or len(url)>3000 or len(source_url)>2500:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
            if published.tzinfo is None: continue
            if published < now - timedelta(days=int(days)) or published > now + timedelta(hours=6): continue
        except (ValueError, TypeError, OverflowError):
            continue
        key = re.sub(r"[^\w]", "", title.casefold())
        if key in seen: continue
        seen.add(key)
        results.append(dict(title=title, url=url, publisher=publisher, publisher_url=source_url,
                            published=published.astimezone(timezone.utc).isoformat()))
    results.sort(key=lambda row: row["published"], reverse=True)
    return results[:40]

_lock = threading.Lock()
_recent = []
def fetch_feed(url):
    opener = build_opener(NewsRedirect())
    req = Request(url, headers={"User-Agent": "AgriDesk/1.0 research discovery", "Accept": "application/rss+xml, application/xml"})
    with opener.open(req, timeout=9) as response:
        raw = response.read(1_500_001)
        if len(raw) > 1_500_000: raise ResearchUnavailable("News feed response too large")
        return raw

def search(payload):
    topic, category, days, language = validate(payload)
    rss, news, web = links(topic, category, days, language)
    with _lock:
        now = time.monotonic()
        _recent[:] = [t for t in _recent if now-t < 60]
        if len(_recent) >= 8 or (_recent and now-_recent[-1] < 2):
            raise ResearchLimit("Search limit reached. Wait briefly or use the Google search link.")
        _recent.append(now)
    try:
        results = parse_feed(fetch_feed(rss), days)
    except Exception as exc:
        raise ResearchUnavailable("Google News feed is temporarily unavailable. Open Google News or Google Search directly.") from exc
    return {"provider": "Google News RSS", "results": results, "news_url": news, "web_url": web}
