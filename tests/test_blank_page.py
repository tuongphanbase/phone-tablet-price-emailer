"""A page with only scripts (Nguyễn Kim now and then) is the site not answering."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from phone_prices import collect, fetch  # noqa: E402


class Answer:
    def __init__(self, text, status=200):
        self.text, self.status_code, self.encoding = text, status, "utf-8"


BLANK = '<html><head><script src="/a.js"></script></head><body><script>var x=1;</script></body></html>'
PAGE = '<html><head><title>Điện thoại</title></head><body><div>iPhone 17 29.990.000₫</div></body></html>'


class BlankPageTest(unittest.TestCase):
    def test_blank_page_is_not_a_page(self):
        self.assertTrue(fetch.is_blank_page(BLANK))
        self.assertFalse(fetch.is_blank_page(PAGE))
        self.assertFalse(fetch.is_blank_page("<html><body><p>Không có sản phẩm nào phù hợp.</p></body></html>"))

    def test_fetch_raises_once_without_retrying(self):
        with mock.patch.object(fetch.requests, "get", return_value=Answer(BLANK)) as get:
            with self.assertRaises(fetch.BlankPage):
                fetch.fetch_http("https://shop.example/dien-thoai")
        self.assertEqual(get.call_count, 1)
        with mock.patch.object(fetch.requests, "get", return_value=Answer(PAGE)):
            self.assertEqual(fetch.fetch_http("https://shop.example/dien-thoai"), PAGE)
        with mock.patch.object(fetch.requests, "get", return_value=Answer('{"data": []}')):
            self.assertEqual(fetch.fetch_http("https://api.example/x"), '{"data": []}')  # JSON is not HTML

    def test_the_shop_is_reported_as_not_answering(self):
        shop = {"id": "nk", "name": "Nguyễn Kim", "parser": "auto", "pages": {"phone": ["https://nk.example/p"]}}
        with mock.patch.object(fetch.requests, "get", return_value=Answer(BLANK)):
            result = collect.collect([shop], workers=1)
        health = result["shops"][0]
        self.assertEqual(health["status"], "failed")
        self.assertIn("blank page", health["errors"][0])
        self.assertNotIn("no products found", health["errors"][0])


if __name__ == "__main__":
    unittest.main()
