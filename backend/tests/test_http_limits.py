import unittest
from unittest.mock import MagicMock, patch

from backend.adapters.http.adapter import execute, prepare
from backend.errors import ConfigError, OperationError


class HTTPResponseLimits(unittest.TestCase):
    def test_limit_configuration(self):
        self.assertEqual(prepare({'base_url': 'http://example.invalid'}).max_response_mib, 2)
        for value in (0, 65, True, '16', 1.5):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                prepare({'base_url': 'http://example.invalid', 'max_response_mib': value})

    def test_reads_bounded_response_and_accepts_larger_configured_payload(self):
        raw = b'{"text":"' + b'x' * (2 * 1024 * 1024) + b'"}'
        for limit, succeeds in ((2, False), (16, True)):
            with self.subTest(limit=limit):
                response = MagicMock()
                response.read.side_effect = lambda count: raw[:count]
                opener = MagicMock()
                opener.open.return_value.__enter__.return_value = response
                target = prepare({'base_url': 'http://example.invalid', 'max_response_mib': limit})
                with patch('backend.adapters.http.adapter.opener', return_value=opener):
                    if succeeds:
                        self.assertEqual(len(execute(target, {'path': '/'}, {})['text']), 2 * 1024 * 1024)
                    else:
                        with self.assertRaisesRegex(OperationError, 'configured 2 MiB'):
                            execute(target, {'path': '/'}, {})
                response.read.assert_called_once_with(limit * 1024 * 1024 + 1)
