import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from notify_telegram import notify, message


class NotificationTests(unittest.TestCase):
    def test_disabled_and_quiet_do_not_open_network(self):
        with patch('notify_telegram.build_opener') as opener:
            self.assertEqual(notify({'prepared': 1}, {}), 'disabled')
            self.assertEqual(notify({'prepared': 0, 'refused': 1},
                                    {'GZS_TELEGRAM_ENABLED': '1'}), 'quiet')
            opener.assert_not_called()

    def test_only_new_outcomes(self):
        self.assertIsNone(message({'already_prepared': 1, 'refused': 2}))
        self.assertIn('New pairs refused: 1', message({'newly_refused': 1}))

    def test_ride_details_are_opt_in_and_sdk_status_is_explicit(self):
        ride = {'sdk_validation': 'passed', 'zwift_distance_m': 43630,
                'zwift_ascent_m': 528, 'garmin_timer_seconds': 6714, 'secret': 'hidden'}
        counts = {'prepared': 1}
        plain = message(counts, [ride])
        self.assertIn('SDK validation passed', plain)
        self.assertNotIn('43.6', plain)
        detailed = message(counts, [ride], include_details=True)
        self.assertIn('43.6 km', detailed)
        self.assertIn('528 m', detailed)
        self.assertIn('1h 51m 54s', detailed)
        self.assertNotIn('hidden', detailed)
        self.assertIn('do not import', message({'prepared': 1, 'sdk_failed': 1},
                                                [{'sdk_validation': 'failed'}]))
        self.assertIn('not recorded', message(counts, [{}]))
        self.assertIsNone(message({'already_prepared': 1}, [ride], True))

    def test_delivery_no_private_activity_data(self):
        with tempfile.TemporaryDirectory() as folder:
            token = Path(folder) / 'bot-token'
            token.write_text('123:fake_test_token')
            token.chmod(0o600)
            env = {'GZS_TELEGRAM_ENABLED': '1', 'GZS_TELEGRAM_TOKEN_FILE': str(token),
                   'GZS_TELEGRAM_CHAT_ID': '12345'}
            with patch('notify_telegram.build_opener') as factory:
                response = MagicMock()
                response.read.return_value = b'{"ok":true}'
                factory.return_value.open.return_value.__enter__.return_value = response
                self.assertEqual(notify({'prepared': 1, 'secret': 'hidden'}, env), 'sent')
                req = factory.return_value.open.call_args.args[0]
                body = json.loads(req.data)
                self.assertEqual(body['chat_id'], '12345')
                self.assertNotIn('hidden', body['text'])
                self.assertIn('Nothing uploaded', body['text'])
                self.assertEqual(factory.return_value.open.call_args.kwargs['timeout'], 10)
            token.chmod(0o644)
            with patch('notify_telegram.build_opener') as factory:
                self.assertEqual(notify({'prepared': 1}, env), 'failed')
                factory.assert_not_called()

    def test_missing_configuration_is_safe_failure(self):
        self.assertEqual(notify({'prepared': 1}, {'GZS_TELEGRAM_ENABLED': '1'}), 'failed')


if __name__ == '__main__':
    unittest.main()
