"""Local model configuration and an explicit, potentially billed connectivity check."""

import argparse
import getpass
import json
import os
import sys
import urllib.error
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.llm import CONFIG_PATH, LLM


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    setup = sub.add_parser('setup', help='Save settings locally; never calls the provider.')
    setup.add_argument('--base-url', default='https://www.bb-api.com/v1')
    setup.add_argument('--model', default='gpt-6.1-sol')
    setup.add_argument('--api-type', choices=['responses', 'chat_completions'], default='responses')
    sub.add_parser('check', help='Send one small request to the configured provider; may incur charges.')
    args = parser.parse_args(argv)
    if args.action == 'setup':
        if not sys.stdin.isatty():
            print('Run setup in an interactive terminal to enter the API key without echo.')
            return 1
        url = urlsplit(args.base_url)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            print('Use an HTTPS API base URL without credentials, query or fragment.')
            return 1
        if not args.model.strip():
            print('A model ID is required.')
            return 1
        key = getpass.getpass('API key (hidden input; not sent until a request is made): ').strip()
        if not key:
            print('No key entered. Existing settings are unchanged.')
            return 1
        cfg = {'base_url': args.base_url.rstrip('/'), 'model': args.model.strip(),
               'api_type': args.api_type, 'api_key': key}
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_suffix('.tmp')
        try:
            with tmp.open('w', encoding='utf-8') as f:
                if os.name != 'nt':
                    os.fchmod(f.fileno(), 0o600)
                json.dump(cfg, f, ensure_ascii=True, indent=2)
                f.write('\n')
            tmp.replace(CONFIG_PATH)
        except OSError:
            print('Could not save private settings. Check local file permissions.')
            return 1
        print('Saved private settings to data/runtime/model.json. No API request was sent.')
        print('Server environment variables take precedence. Restart each server after configuration.')
        print('Optional live check (may incur charges): python -m scripts.model_setup check')
        return 0
    try:
        llm = LLM.from_env(config_path=CONFIG_PATH)
        if not llm.enabled:
            print('Model is not configured. Run setup in an interactive terminal first.')
            return 1
        print('Sending one small connectivity request; provider charges may apply.')
        text = llm.chat('Return only OK.', 'Connectivity check. Return OK.', max_tokens=32)
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Empty text')
    except urllib.error.HTTPError as error:
        print(f'Model check failed (HTTP {error.code}). Verify endpoint, group access, balance and model ID.')
        return 1
    except Exception:
        print('Model check failed. Verify configuration, network and response compatibility; private error details are hidden.')
        return 1
    print('Model check succeeded: received non-empty answer text. Financial-answer correctness is not verified.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
