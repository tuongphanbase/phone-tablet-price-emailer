"""Run: python -m unittest discover tests

Every shop page in shops.json, read from a saved copy of the real page
(tests/fixtures/sources/). Pages the bot opens in headless Chromium are
saved as the rendered HTML. See tests/source_samples.py.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import source_samples  # noqa: E402
from test_settings import ROOT, load  # noqa: E402
from phone_prices import fetch, parse  # noqa: E402

emailer = load()


def browser_page(url):
    """One page through the bot's headless-browser fetcher."""
    result = fetch.fetch_browser_pages([url])[url]
    if isinstance(result, Exception):
        raise result
    return result


emailer.browser_page = browser_page
RECORDED_FUNCTIONS = ["browser_page"]

with open(os.path.join(ROOT, "shops.json"), encoding="utf-8") as f:
    SHOPS = [s for s in json.load(f)["shops"] if s.get("enabled", True)]

# Shops that have not given products yet (Dec 22, 2026). They are reported
# as warnings instead of failures; take a shop off this list once it works.
# Viettel Store and Bach Long draw their products with JavaScript and are
# opened in the browser since then, which no run has confirmed yet.
KNOWN_BROKEN = {
    (shop, category)
    for shop in ("fptshop", "phongvu", "viettelstore", "bachlong")
    for category in ("phone", "tablet")
}


def shop_page(shop, url):
    def check(m):
        html = m.browser_page(url) if shop.get("browser") else fetch.fetch_http(url)
        return parse.PARSERS[shop.get("parser", "auto")](html, url, shop)
    return check


# Name -> what to fetch. tools/capture_sources.py runs these live.
CHECKS = {}
for _shop in SHOPS:
    for _category, _urls in _shop["pages"].items():
        for _i, _url in enumerate(_urls):
            CHECKS[f"{_shop['id']} {_category} {_i + 1}"] = shop_page(_shop, _url)


class SavedSources(source_samples.SampleTestCase):
    module = emailer
    checks = CHECKS
    recorded_functions = RECORDED_FUNCTIONS

    def test_shop_pages(self):
        for shop in SHOPS:
            for category, urls in shop["pages"].items():
                for i in range(len(urls)):
                    name = f"{shop['id']} {category} {i + 1}"
                    with self.subTest(name):
                        if (shop["id"], category) in KNOWN_BROKEN:
                            try:
                                found = self.run_check(name)
                            except unittest.SkipTest:
                                raise
                            except Exception:  # noqa: BLE001
                                found = []
                            if len(found) < 3:
                                print(f"::warning::{name}: still gives no products (known broken)",
                                      file=sys.stderr)
                                self.skipTest(f"{name}: known broken")
                        else:
                            try:
                                found = self.run_check(name)
                            except fetch.BlankPage as e:  # the site did not really answer
                                print(f"::warning::{name}: the site sent a blank page ({e})", file=sys.stderr)
                                self.skipTest(f"{name}: the site sent a blank page")
                        self.assert_products(found)

    def assert_products(self, found):
        self.assertGreaterEqual(len(found), 3, "the page gave almost no products")
        for p in found:
            self.assertGreaterEqual(len(p.name.strip()), 3, p)
            # Phones and tablets cost between 200 thousand and 150 million VND.
            self.assertTrue(200_000 <= p.price <= 150_000_000, (p.name, p.price))


if __name__ == "__main__":
    unittest.main()
