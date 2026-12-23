"""Tests for daily_mood.py. No network: every API answer is mocked.

    python -m unittest discover -s skills/daily-mood/scripts
"""

import io
import json
import unittest
import urllib.error
from datetime import date

import daily_mood

TODAY = date(2030, 3, 10)
KEY = "test-key-not-real"


def answer(values):
    """Seven days ending the day before yesterday (2030-03-08)."""
    days = ["2030-03-0%d" % d for d in range(2, 9)]
    return {
        "success": True,
        "data": {
            "asset": {"class": "crypto", "identifier": "bitcoin", "name": "Bitcoin"},
            "kind": "index",
            "days": 7,
            "series": [{"date": d, "value": v} for d, v in zip(days, values)],
        },
        "meta": None,
    }


class Run:
    def __init__(self, reply=None, argv=("bitcoin",), env=None):
        self.requests = []
        out = io.StringIO()

        def open_url(request, timeout):
            self.requests.append(request)
            if isinstance(reply, Exception):
                raise reply
            body = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
            return io.BytesIO(body)

        env = {"ASSETFEED_API_KEY": KEY} if env is None else env
        self.code = daily_mood.main(list(argv), env, open_url, TODAY, out)
        self.text = out.getvalue()
        self.result = json.loads(self.text)


def http_error(status):
    return urllib.error.HTTPError("https://api.assetfeed.com", status, "x", {}, io.BytesIO(b"{}"))


class RequestTest(unittest.TestCase):
    def test_one_request_for_seven_days_of_the_coin_index(self):
        run = Run(answer([40, 41, 42, 43, 44, 45, 46]))
        (request,) = run.requests
        self.assertEqual(
            request.full_url,
            "https://api.assetfeed.com/api/v2/get_chart_data"
            "?class=crypto&identifier=bitcoin&kind=index&days=7",
        )
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + KEY)

    def test_redirects_are_not_followed_so_the_key_stays_on_the_api_host(self):
        handler = daily_mood.NoRedirect()
        self.assertIsNone(
            handler.redirect_request(None, None, 302, "Found", {}, "https://example.com/")
        )


class ResultTest(unittest.TestCase):
    def test_reports_the_latest_day_that_arrived(self):
        run = Run(answer([40, 41, 42, 43, 44, 45, 46]))
        self.assertEqual(run.code, 0)
        self.assertTrue(run.result["available"])
        self.assertEqual(run.result["coin"], "bitcoin")
        self.assertEqual(run.result["name"], "Bitcoin")
        self.assertEqual(run.result["day"], "2030-03-08")
        self.assertEqual(run.result["value"], 46)
        self.assertEqual(run.result["days_old"], 2)
        self.assertEqual(len(run.result["series"]), 7)

    def test_a_null_day_is_skipped_and_never_turned_into_zero(self):
        run = Run(answer([40, 41, None, 43, 44, 45, None]))
        self.assertEqual(run.result["day"], "2030-03-07")
        self.assertEqual(run.result["value"], 45)
        self.assertEqual(run.result["days_old"], 3)
        self.assertEqual([p["value"] for p in run.result["series"]], [40, 41, None, 43, 44, 45, None])

    def test_zero_is_a_real_score(self):
        run = Run(answer([40, 41, 42, 43, 44, 45, 0]))
        self.assertEqual(run.result["value"], 0)
        self.assertEqual(run.result["day"], "2030-03-08")

    def test_order_of_the_series_does_not_matter(self):
        reply = answer([40, 41, 42, 43, 44, 45, 46])
        reply["data"]["series"].reverse()
        run = Run(reply)
        self.assertEqual(run.result["day"], "2030-03-08")
        self.assertEqual(run.result["series"][0]["date"], "2030-03-02")

    def test_coin_slug_is_lowercased(self):
        run = Run(answer([40] * 7), argv=("Bitcoin",))
        self.assertIn("identifier=bitcoin&", run.requests[0].full_url)


class UnavailableTest(unittest.TestCase):
    def assert_unavailable(self, run, code, words):
        self.assertEqual(run.code, code)
        self.assertFalse(run.result["available"])
        self.assertIn(words, run.result["reason"])
        self.assertNotIn("value", run.result)
        self.assertNotIn(KEY, run.text)

    def test_every_day_null(self):
        self.assert_unavailable(Run(answer([None] * 7)), 0, "no scored day")

    def test_empty_series(self):
        self.assert_unavailable(Run(answer([])), 0, "no scored day")

    def test_no_index_for_this_coin(self):
        self.assert_unavailable(Run(http_error(422)), 0, "HTTP 422")

    def test_rejected_key(self):
        self.assert_unavailable(Run(http_error(401)), 1, "HTTP 401")

    def test_too_many_requests(self):
        self.assert_unavailable(Run(http_error(429)), 1, "HTTP 429")

    def test_network_failure(self):
        self.assert_unavailable(Run(urllib.error.URLError("timed out")), 1, "could not reach")

    def test_reply_that_is_not_json(self):
        self.assert_unavailable(Run(b"<html>"), 1, "unexpected reply")

    def test_reply_with_another_shape(self):
        self.assert_unavailable(Run({"success": False}), 1, "unexpected reply")

    def test_missing_key_makes_no_request(self):
        run = Run(answer([40] * 7), env={})
        self.assert_unavailable(run, 1, "ASSETFEED_API_KEY")
        self.assertEqual(run.requests, [])

    def test_a_trading_pair_is_not_a_slug(self):
        run = Run(answer([40] * 7), argv=("BTC/USDT",))
        self.assert_unavailable(run, 1, "slug")
        self.assertEqual(run.requests, [])


if __name__ == "__main__":
    unittest.main()
