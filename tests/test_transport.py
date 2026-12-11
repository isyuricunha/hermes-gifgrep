import io
import ssl
import unittest
from http.client import IncompleteRead, BadStatusLine
from urllib.error import HTTPError, URLError
from urllib.request import Request
from unittest.mock import Mock, patch
import client

class TransportTest(unittest.TestCase):
    def get(self, data, cap=64):
        opener = Mock()
        opener.open.return_value = io.BytesIO(data)
        return client.request_json(Request("https://example.test/api"), opener=opener,
                                   provider="Test", timeout=10, max_bytes=cap)

    def test_size_and_malformed_json(self):
        self.assertEqual(self.get(b'{"ok":true}'), {"ok": True})
        self.assertEqual(self.get(b'"abc"', 5), "abc")
        for data, cap in ((b'x'*65, 64), (b'['*1500+b']'*1500, 4000), (b'private-invalid-json', 64)):
            with self.subTest(cap=cap):
                with self.assertRaises(client.GifError) as err:
                    self.get(data, cap)
                self.assertNotIn("private-invalid-json", str(err.exception))

    def test_truncated_transport_and_tls_errors_are_sanitized(self):
        for failure, expected in ((IncompleteRead(b"private-body", 10), client.ProviderUnavailable),
                                  (BadStatusLine("private-body"), client.GifError),
                                  (ssl.SSLError("private-body"), client.GifError),
                                  (URLError(ssl.SSLError("private-body")), client.GifError)):
            opener = Mock()
            stream = Mock()
            stream.__enter__ = Mock(return_value=stream)
            stream.__exit__ = Mock(return_value=False)
            stream.read1.side_effect = failure
            opener.open.return_value = stream
            with self.subTest(failure=type(failure).__name__), self.assertRaises(expected) as err:
                client.request_json(Request("https://example.test/api"), opener=opener, provider="Test", timeout=10, max_bytes=64)
            self.assertNotIn("private-body", str(err.exception))
            stream.__exit__.assert_called_once()

    def test_slow_response_stops_on_deadline(self):
        with patch.object(client.time, "monotonic", side_effect=[0, 0, 11]):
            with self.assertRaisesRegex(client.ProviderUnavailable, "timed out"):
                self.get(b'{}')

    def test_access_denial_and_missing_reaction(self):
        opener = Mock()
        for code, expected in ((403, client.GifError), (404, client.ReactionNotFound),
                               (429, client.ProviderUnavailable), (503, client.ProviderUnavailable)):
            opener.open.side_effect = HTTPError("https://example.test/private", code, "private", {}, None)
            with self.assertRaises(expected) as err:
                client.request_json(Request("https://example.test/api"), opener=opener,
                                    provider="Test", timeout=10, max_bytes=64, not_found="No matching reaction.")
            self.assertNotIn("private", str(err.exception))
