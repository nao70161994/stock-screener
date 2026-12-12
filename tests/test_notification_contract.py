"""Offline coverage of the stock notification's HTTP body, not ntfy delivery."""
import os
import unittest
from unittest.mock import Mock, patch

import pandas as pd
import requests
from src import screener


def many_candidates():
    # Reverse order deliberately: notify must preserve the input ranking.
    return pd.DataFrame([
        {
            "Code": str(10000 + i), "CompanyName": f"合成会社{i:03d}",
            "Price": 1234, "PER": 10.5, "PBR": 1.6, "ROE": 12.3,
            "Sales_growth": 25.3, "OP_growth": 15.2,
        }
        for i in reversed(range(100))
    ])


class NotificationTransportTests(unittest.TestCase):
    def setUp(self):
        topic = patch.dict(os.environ, {"NTFY_TOPIC": "synthetic-notify-test"})
        topic.start()
        self.addCleanup(topic.stop)
        # An accidental request through any other requests call should also fail the test.
        network = patch.object(requests.sessions.Session, "request",
                               side_effect=AssertionError("Live HTTP is forbidden"))
        network.start()
        self.addCleanup(network.stop)

    def test_large_japanese_result_preserves_all_rows_in_one_utf8_post(self):
        candidates = many_candidates()
        with patch.object(screener.requests, "post", return_value=Mock(status_code=200)) as post:
            screener.notify(candidates)

        post.assert_called_once()
        self.assertEqual(post.call_args.args, ("https://ntfy.sh/synthetic-notify-test",))
        raw_body = post.call_args.kwargs["data"]
        # This is the provider's inline-message boundary. Server-side attachment
        # conversion and Android delivery are not exercised by this offline test.
        self.assertGreater(len(raw_body), 4096)
        lines = raw_body.decode("utf-8", errors="strict").splitlines()
        self.assertEqual(lines[0], "【割安成長株スクリーニング】100銘柄")
        actual_rows = [line for line in lines[1:] if line and not line.startswith(" ")]
        expected_rows = [
            f"{row.Code} {row.CompanyName} ¥1,234" for row in candidates.itertuples()
        ]
        self.assertEqual(actual_rows, expected_rows)

    def test_large_notification_http_429_does_not_automatically_retry(self):
        with patch.object(screener.requests, "post", return_value=Mock(status_code=429)) as post:
            with self.assertRaisesRegex(RuntimeError, "ntfy HTTP 429"):
                screener.notify(many_candidates())
        post.assert_called_once()

    def test_large_notification_timeout_does_not_automatically_retry(self):
        with patch.object(screener.requests, "post", side_effect=requests.Timeout) as post:
            with self.assertRaises(requests.Timeout):
                screener.notify(many_candidates())
        post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
