"""Run: python -m unittest discover tests

Notes for the emailer dashboard: no price from any shop leaves an error (and
no email); shops that came back empty leave a warning.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import phone_tablet_price_emailer as emailer  # noqa: E402


def shop(name, count):
    return {"id": name.lower(), "name": name, "count": count, "status": "ok" if count else "failed", "errors": []}


class StatusNotes(unittest.TestCase):
    def test_no_prices_is_an_error(self):
        snap = {"items": [], "shops": [shop("Tiki", 0), shop("FPT", 0)]}
        out = io.StringIO()
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with mock.patch.object(emailer, "run_collect", return_value=(snap, {})), \
                        contextlib.redirect_stdout(out):
                    emailer.cmd_generate()
                self.assertFalse(os.path.exists(emailer.EMAIL_DIR))
            finally:
                os.chdir(cwd)
        self.assertIn("::error title=bot-status::Không lấy được giá ở cửa hàng nào (2 cửa hàng)", out.getvalue())

    def test_empty_shops_are_a_warning(self):
        snap = {"items": [{"shop": "a"}], "shops": [shop("A", 1), shop("Tiki", 0)]}
        out = io.StringIO()
        # Stop right after the status note: the rest of generate is covered elsewhere.
        with mock.patch.object(emailer, "run_collect", return_value=(snap, {})), \
                mock.patch.object(emailer, "now_local", side_effect=StopIteration), \
                mock.patch.object(emailer.shutil, "rmtree"), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(StopIteration):
                emailer.cmd_generate()
        self.assertIn("::warning title=bot-status::1/2 cửa hàng không lấy được giá: Tiki.", out.getvalue())


if __name__ == "__main__":
    unittest.main()
