"""The history chart: watched models, biggest cuts, and the email image."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import phone_tablet_price_emailer as bot  # noqa: E402
from phone_prices import collect, report  # noqa: E402


def item(name, price, shop="a"):
    key = {"iPhone 16": "16 apple iphone|128gb"}.get(name, name.lower() + "|64gb")
    return {"name": name, "model": name, "price": price, "shop": shop, "shop_name": f"Shop {shop}",
            "url": f"{shop}/{name}", "key": key, "category": "phone"}


def context(items, models=None, listings=None):
    return {"today": "2026-12-22", "groups": collect.group_by_model(items), "snapshot": {"items": items, "shops": []},
            "watchlist": [{"match": "iphone 16 128gb"}], "changes": [], "now_label": "", "date_label": "",
            "history": {"models": {k: {"best": v} for k, v in (models or {}).items()},
                        "items": {k: {"prices": v} for k, v in (listings or {}).items()}}}


class ChartTest(unittest.TestCase):
    def test_watched_model_then_biggest_cuts(self):
        items = [item("iPhone 16", 90), item("X", 60), item("X", 70, "b"), item("Y", 80), item("Z", 100)]
        chart = report.history_chart(context(
            items, {"16 apple iphone|128gb": [["2026-10-01", 100, "a"], ["2026-12-01", 9, "b"], ["2026-12-20", 90, "a"]]},
            {"a|a/X": [["2026-11-01", 100], ["2026-12-20", 60]], "b|b/X": [["2026-11-01", 100], ["2026-12-20", 70]],
             "a|a/Y": [["2026-11-01", 100], ["2026-12-20", 80]], "a|a/Z": [["2026-11-01", 90], ["2026-12-20", 100]]}))
        self.assertEqual([t.split(":")[0] for t in chart["text"]],
                         ["- iPhone 16 (Shop a)", "- X (Shop a)", "- Y (Shop a)"])
        self.assertIn("thấp nhất 90 ₫", chart["text"][0])  # the misread 9 is not drawn

    def test_misread_price_today_is_not_a_cut(self):
        chart = report.history_chart(context(
            [item("X", 10)], listings={"a|a/X": [["2026-11-01", 100], ["2026-12-01", 101], ["2026-12-22", 10]]}))
        self.assertIn("Chưa đủ lịch sử", chart["html"])

    def test_section_and_image_reach_the_email(self):
        ctx = context([item("iPhone 16", 90)], {"16 apple iphone|128gb": [["2026-10-01", 100, "a"], ["2026-12-20", 90, "a"]]})
        ctx["chart"] = report.history_chart(ctx)
        _, html, text = report.build_email(ctx)
        self.assertIn("cid:pricechart", html)
        self.assertIn("BIỂU ĐỒ THAY ĐỔI GIÁ", text)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bot, "EMAIL_DIR", tmp):
            for name, data in (("subject.txt", b"s"), ("body.txt", b"t"), ("body.html", html.encode()),
                               ("chart.png", ctx["chart"]["png"])):
                with open(os.path.join(tmp, name), "wb") as f:
                    f.write(data)
            env = {"GMAIL_ADDRESS": "a@example.com", "GMAIL_APP_PASSWORD": "x", "PHONE_RECIPIENT": "b@example.com"}
            with mock.patch.dict(os.environ, env), mock.patch.object(bot.botkit, "send_email") as send, \
                    contextlib.redirect_stdout(io.StringIO()):
                bot.cmd_send()
        self.assertEqual([p["Content-ID"] for p in send.call_args[0][0].walk() if p.get_content_type() == "image/png"],
                         ["<pricechart>"])


if __name__ == "__main__":
    unittest.main()
