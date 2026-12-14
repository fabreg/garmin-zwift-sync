from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from health_notify import notify_health


class HealthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {'GZS_TELEGRAM_ENABLED': '1'}

    def test_issue_dedup_and_recovery(self):
        with patch('health_notify.send_text', return_value='sent') as send:
            self.assertEqual(notify_health(self.root, 'processing', ['sdk'], self.env), 'sent')
            self.assertEqual(notify_health(self.root, 'processing', ['sdk'], self.env), 'quiet')
            self.assertEqual(notify_health(self.root, 'processing', [], self.env, checked=False), 'quiet')
            self.assertEqual(notify_health(self.root, 'processing', [], self.env), 'sent')
            self.assertEqual(notify_health(self.root, 'processing', [], self.env), 'quiet')
            self.assertEqual(send.call_count, 2)
            self.assertIn('previous errors', send.call_args.args[0])

    def test_failed_delivery_retried_and_components_separate(self):
        with patch('health_notify.send_text', side_effect=['failed', 'sent', 'sent']) as send:
            self.assertEqual(notify_health(self.root, 'processing', ['fatal'], self.env), 'failed')
            self.assertFalse((self.root / 'health-processing.json').exists())
            self.assertEqual(notify_health(self.root, 'processing', ['fatal'], self.env), 'sent')
            self.assertEqual(notify_health(self.root, 'verification', ['fatal'], self.env), 'sent')
            self.assertEqual(send.call_count, 3)

    def test_disabled_no_state_or_network(self):
        with patch('health_notify.send_text') as send:
            self.assertEqual(notify_health(self.root, 'processing', ['fatal'], {}), 'disabled')
            self.assertEqual(list(self.root.iterdir()), [])
            send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
