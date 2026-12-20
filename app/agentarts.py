"""Server-side client for the bounded AgentArts financial-analysis workflow."""

import hashlib
import json
import os
import re
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

PROTOCOL = 'huoyan-filing-v1'
RESPONSE_LIMIT = 256 * 1024
REQUEST_LIMIT = 128 * 1024


class AgentArts:
    def __init__(self, url='', api_key='', *, auth='api_key', access_key='', secret_key='',
                 security_token='', region='cn-southwest-2', transport=None):
        self._url, self._api_key, self._transport = url.strip(), api_key.strip(), transport
        self._auth = auth.strip().lower()
        self._access_key, self._secret_key = access_key.strip(), secret_key.strip()
        self._security_token, self._region = security_token.strip(), region.strip()
        credentials = (self._access_key and self._secret_key if self._auth == 'iam'
                       else self._api_key if self._auth == 'api_key' else '')
        self.configured = bool(self._url and credentials)
        self.cache_id = hashlib.sha256(self._url.encode()).hexdigest() if self.configured else ''
        self.connected = False

    @classmethod
    def from_env(cls):
        return cls(
            os.getenv('HUOYAN_AGENTARTS_URL', ''), os.getenv('HUOYAN_AGENTARTS_API_KEY', ''),
            auth=os.getenv('HUOYAN_AGENTARTS_AUTH', 'api_key'),
            access_key=os.getenv('HUAWEICLOUD_SDK_AK', ''), secret_key=os.getenv('HUAWEICLOUD_SDK_SK', ''),
            security_token=os.getenv('HUAWEICLOUD_SDK_SECURITY_TOKEN', ''),
            region=os.getenv('HUOYAN_AGENTARTS_REGION', 'cn-southwest-2'),
        )

    def _headers(self, url, body, session_id):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json',
                   'X-Hw-Agentarts-Session-Id': session_id}
        if self._auth == 'api_key':
            headers['Authorization'] = f'Bearer {self._api_key}'
            return headers
        if (not re.fullmatch(r'[a-z]+(?:-[a-z0-9]+)+', self._region)
                or not url.hostname.endswith(f'.{self._region}.huaweicloud-agentarts.com')
                or url.port not in (None, 443)):
            raise ValueError('Invalid AgentArts IAM endpoint')
        try:
            from apig_sdk import signer
        except ImportError:
            raise ValueError('Huawei Cloud API Gateway signing SDK is not installed') from None
        headers['X-Sdk-Content-Sha256'] = 'UNSIGNED-PAYLOAD'
        if self._security_token:
            headers['X-Security-Token'] = self._security_token
        # AgentArts gateways may rewrite routing queries; V11 signs only the path.
        signed = signer.HttpRequest('POST', url._replace(query='').geturl(), headers, body)
        request_signer = signer.Signer(algorithm='V11-HMAC-SHA256', region_id=self._region)
        request_signer.Key, request_signer.Secret = self._access_key, self._secret_key
        request_signer.Sign(signed)
        return signed.headers

    def _invoke(self, payload, timeout, session_id):
        url = urlsplit(self._url)
        if (not self.configured or url.scheme != 'https' or not url.hostname or url.username is not None
                or url.password is not None or url.fragment
                or not url.path.rstrip('/').endswith('/invocations')):
            raise ValueError('Invalid AgentArts runtime endpoint')
        body = json.dumps(payload, ensure_ascii=False)
        content_bytes = body.encode('utf-8')
        if len(content_bytes) > REQUEST_LIMIT:
            raise ValueError('AgentArts payload exceeds limit')
        headers = self._headers(url, body, session_id)
        with httpx.Client(transport=self._transport, follow_redirects=False, timeout=httpx.Timeout(timeout, connect=8)) as client:
            with client.stream('POST', self._url, headers=headers, content=content_bytes) as response:
                response.raise_for_status()
                content = bytearray()
                for chunk in response.iter_bytes(chunk_size=16384):
                    if len(content) + len(chunk) > RESPONSE_LIMIT:
                        raise ValueError('AgentArts response exceeds limit')
                    content.extend(chunk)
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError('Invalid AgentArts response')
        return data

    def bound(self, kind, verify):
        """Only the application can supply this filing-check callback."""
        self.connected = False
        session_id = uuid4().hex
        plan = self._invoke({'protocol': PROTOCOL, 'phase': 'plan', 'report_kind': kind}, 12, session_id)
        if plan != {'action': 'verify_filing'}:
            raise ValueError('Unsupported AgentArts action')
        verification = verify()
        return AgentArtsReading(self, kind, verification, session_id), verification

    def check_question_workflow(self):
        check = self._invoke({'protocol': PROTOCOL, 'phase': 'question_check', 'report_kind': 'annual'},
                             12, uuid4().hex)
        if check != {'action': 'answer_question'}:
            raise ValueError('Unsupported AgentArts question workflow')

    def for_question(self, kind):
        return AgentArtsQuestion(self, kind)


def _model_result(data):
    model = data.get('model')
    if not isinstance(data.get('analysis'), dict) or not isinstance(model, str) or not model.strip() or len(model) > 160:
        raise ValueError('Invalid AgentArts analysis')
    return json.dumps(data['analysis'], ensure_ascii=False), model


class AgentArtsReading:
    enabled = True
    model = ''

    def __init__(self, runtime, kind, verification, session_id):
        self.runtime, self.kind, self._session_id = runtime, kind, session_id
        # Retain the detailed local result in the report. The runtime only receives its outcome.
        self.outcome = ({'status': verification['status'], 'comparable_indicators': len(verification['facts'])}
                        if verification else {'status': 'not_found', 'comparable_indicators': 0})

    @property
    def cache_id(self):
        return self.runtime.cache_id

    def chat(self, system, user, max_tokens=400, timeout=None):
        data = self.runtime._invoke({'protocol': PROTOCOL, 'phase': 'analyze', 'report_kind': self.kind,
                                     'facts': json.loads(user), 'verification': self.outcome,
                                     'instructions': system, 'max_tokens': max_tokens}, timeout or 120, self._session_id)
        text, self.model = _model_result(data)
        return text


class AgentArtsQuestion:
    def __init__(self, runtime, kind):
        self.runtime, self.kind = runtime, kind
        self.model = ''
        self.question_id = None
        self.invoked = False

    def chat(self, system, user, max_tokens=5000, timeout=None):
        question_id = uuid4().hex[:16]
        self.invoked = True
        data = self.runtime._invoke({'protocol': PROTOCOL, 'phase': 'question', 'report_kind': self.kind,
                                     'question_id': question_id,
                                     'facts': json.loads(user), 'instructions': system, 'max_tokens': max_tokens},
                                    timeout or 65, uuid4().hex)
        if 'question_id' in data:
            if data['question_id'] != question_id:
                raise ValueError('Mismatched AgentArts question receipt')
            self.question_id = question_id
        text, self.model = _model_result(data)
        return text
