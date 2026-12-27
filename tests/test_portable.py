import sys
import unittest
from unittest.mock import patch

if sys.platform != "darwin":
    from better_speedtest import portable


@unittest.skipIf(sys.platform == "darwin", "Windows and Linux backend")
class UploadRetry(unittest.TestCase):
    def test_reconnect(self):
        transfer = portable.Transfers()

        def upload(*args, **kwargs):
            if session.call_count == 1:
                raise portable.requests.ConnectionError("interrupted")
            if transfer.totals[1]:
                transfer.stop.set()
                raise portable.requests.ConnectionError("stopped")
            return response

        with patch.object(portable.requests, "Session") as session:
            response = session.return_value.__enter__.return_value.post.return_value
            response.__enter__.return_value.status_code = 200
            session.return_value.__enter__.return_value.post.side_effect = upload
            transfer.worker(1)
        self.assertEqual(transfer.retries, 1)
        self.assertFalse(transfer.errors)
        self.assertEqual(session.call_count, 2)
        self.assertGreater(transfer.totals[1], 0)

    def test_retry_limit(self):
        transfer = portable.Transfers()
        with patch.object(portable.requests, "Session", side_effect=portable.requests.Timeout):
            transfer.worker(1)
        self.assertEqual(transfer.retries, 3)
        self.assertEqual(len(transfer.errors), 1)
