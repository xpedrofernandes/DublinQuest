"""Check browser target guards without opening a browser or touching a database."""
import os
import unittest
from unittest.mock import patch

from ui import disposable_base


class BrowserTargetTests(unittest.TestCase):
    def test_explicit_disposable_loopback_target(self):
        for host in ('localhost', '127.0.0.1'):
            url = f'http://{host}:8001'
            with self.subTest(host=host), patch.dict(os.environ,
                    {'DQ_TEST_URL': url, 'DQ_DISPOSABLE_TEST_DB': '1'}, clear=True):
                self.assertEqual(disposable_base(), url)

    def test_missing_opt_in_and_unsafe_targets_are_refused(self):
        cases = [
            {},
            {'DQ_TEST_URL': 'http://localhost:8001'},
            {'DQ_TEST_URL': 'http://localhost:8000', 'DQ_DISPOSABLE_TEST_DB': '1'},
            {'DQ_TEST_URL': 'http://localhost', 'DQ_DISPOSABLE_TEST_DB': '1'},
            {'DQ_TEST_URL': 'https://dublinquest.onrender.com', 'DQ_DISPOSABLE_TEST_DB': '1'},
            {'DQ_TEST_URL': 'http://example.com:8001', 'DQ_DISPOSABLE_TEST_DB': '1'},
            {'DQ_TEST_URL': 'http://user:password@localhost:8001', 'DQ_DISPOSABLE_TEST_DB': '1'},
            {'DQ_TEST_URL': 'http://localhost:8001/path', 'DQ_DISPOSABLE_TEST_DB': '1'},
        ]
        for environment in cases:
            with self.subTest(environment=environment), patch.dict(os.environ, environment, clear=True):
                with self.assertRaises(ValueError):
                    disposable_base()


if __name__ == '__main__':
    unittest.main()
