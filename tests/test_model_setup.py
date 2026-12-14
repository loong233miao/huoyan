import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import model_setup


class ModelSetupTest(unittest.TestCase):
    def test_setup_saves_key_privately_without_printing_it_or_calling_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'model.json'
            out = io.StringIO()
            with mock.patch.object(model_setup, 'CONFIG_PATH', path), \
                 mock.patch('sys.stdin.isatty', return_value=True), \
                 mock.patch.object(model_setup.getpass, 'getpass', return_value='test-private-key'), \
                 mock.patch('urllib.request.urlopen') as opened, contextlib.redirect_stdout(out):
                self.assertEqual(model_setup.main(['setup']), 0)
            cfg = json.loads(path.read_text())
            self.assertEqual(cfg['api_type'], 'responses')
            self.assertEqual(cfg['model'], 'gpt-6.1-sol')
            self.assertEqual(cfg['api_key'], 'test-private-key')
            self.assertNotIn('test-private-key', out.getvalue())
            opened.assert_not_called()

    def test_check_without_key_sends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('os.environ', {}, clear=True):
            with mock.patch.object(model_setup, 'CONFIG_PATH', Path(tmp) / 'absent.json'), \
                 mock.patch('urllib.request.urlopen') as opened, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(model_setup.main(['check']), 1)
            opened.assert_not_called()

    def test_check_errors_do_not_leak_provider_details(self):
        with mock.patch.object(model_setup.LLM, 'from_env') as load:
            load.return_value.enabled = True
            load.return_value.chat.side_effect = OSError('upstream secret-key and private body')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(model_setup.main(['check']), 1)
            self.assertNotIn('secret-key', out.getvalue())
            self.assertIn('failed', out.getvalue())

    def test_check_requires_valid_text(self):
        with mock.patch.object(model_setup.LLM, 'from_env') as load:
            load.return_value.enabled = True
            load.return_value.chat.return_value = 'OK'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(model_setup.main(['check']), 0)

    def test_empty_input_keeps_existing_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'model.json'
            path.write_text('{"api_key":"existing-test-key"}')
            before = path.read_bytes()
            with mock.patch.object(model_setup, 'CONFIG_PATH', path), \
                 mock.patch('sys.stdin.isatty', return_value=True), \
                 mock.patch.object(model_setup.getpass, 'getpass', return_value=''), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(model_setup.main(['setup']), 1)
            self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
