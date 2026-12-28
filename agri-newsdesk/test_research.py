import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from xml.sax.saxutils import escape
import research

def fixture():
    date = format_datetime(datetime.now(timezone.utc))
    def item(title, link, source="https://publisher.example"):
        return f'<item><title>{escape(title)}</title><link>{escape(link)}</link><pubDate>{date}</pubDate><source url="{escape(source)}">Example publisher</source></item>'
    return ("<rss><channel>"+item("Wheat price", "https://news.google.com/rss/articles/one")+item("Wheat price", "https://news.google.com/rss/articles/two")+item("Untrusted link","https://bad.example/x")+item("Bad publisher","https://news.google.com/rss/articles/three","javascript:alert(1)")+"</channel></rss>").encode()

class ResearchTests(unittest.TestCase):
    def setUp(self):
        research._recent.clear()

    def test_validate_and_filters(self):
        p={"topic":"Rajasthan wheat","category":"Markets","days":"7","language":"English"}
        rss,news,web=research.links(*research.validate(p))
        self.assertEqual(urlparse(rss).hostname,"news.google.com")
        self.assertIn("mandi price",parse_qs(urlparse(rss).query)["q"][0])
        self.assertIn("when:7d",parse_qs(urlparse(news).query)["q"][0])
        self.assertEqual(parse_qs(urlparse(web).query)["tbs"],["qdr:w"])
        for invalid in [{"topic":"x"}, {"topic":"valid", "days":"365"},{"topic":"https://evil.example"},{"topic":"valid","language":"xxx"},{"topic":"valid","category":"xxx"}]:
            with self.assertRaises(ValueError): research.validate(invalid)

    def test_parse_sources_no_duplicates_or_unsafe_urls(self):
        rows=research.parse_feed(fixture(),"7")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["publisher"],"Example publisher")
        self.assertEqual(rows[0]["url"],"https://news.google.com/rss/articles/one")
        self.assertNotIn("body",rows[0])

    def test_search_and_limit(self):
        with patch("research.fetch_feed",return_value=fixture()) as fetch:
            r=research.search({"topic":"Rajasthan wheat"})
            self.assertEqual(r["provider"],"Google News RSS")
            self.assertEqual(len(r["results"]),1)
            fetch.assert_called_once()
            with self.assertRaises(research.ResearchLimit):
                research.search({"topic":"Rajasthan wheat"})
    
    def test_unavailable_not_invented(self):
        with patch("research.fetch_feed",side_effect=TimeoutError):
            with self.assertRaises(research.ResearchUnavailable):
                research.search({"topic":"Rajasthan wheat"})
