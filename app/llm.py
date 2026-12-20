"""Optional OpenAI-compatible model adapter (e.g. Huawei Cloud MaaS) plus a number firewall.

Disabled unless base URL, API key and model are set in the private config or server environment.
The key never reaches the browser. Only the user's question and already-computed lines are sent, never the PDF.
"""
import json
import os
import re
import urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path

NUMBER = re.compile(r"\d+(?:\.\d+)?")
SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
CONFIG_PATH = Path(__file__).resolve().parent.parent / 'data/runtime/model.json'


def _norm(token):
    try:
        return str(Decimal(token).quantize(Decimal("0.01")))
    except InvalidOperation:
        return token


def firewall(text, allowed):
    """Drop every sentence that contains a number not present in the computed facts. Returns (text, dropped)."""
    ok = {_norm(a) for a in allowed} | {_norm(str(i)) for i in range(11)}
    kept, dropped = [], 0
    for sentence in SENTENCE.findall(text or ""):
        if not sentence.strip():
            continue
        if all(_norm(n) in ok for n in NUMBER.findall(sentence.replace(",", ""))):
            kept.append(sentence.strip())
        else:
            dropped += 1
    return "".join(kept), dropped


class LLM:
    def __init__(self, base_url=None, api_key=None, model=None, timeout=20, api_type='chat_completions'):
        if api_type not in ('chat_completions', 'responses'):
            raise ValueError('Unsupported model API type; use chat_completions or responses.')
        self.base_url, self.api_key, self.model, self.timeout = (base_url or "").rstrip("/"), api_key, model, timeout
        self.api_type = api_type

    @classmethod
    def from_env(cls, config_path=None):
        path = Path(config_path) if config_path is not None else CONFIG_PATH
        try:
            settings = json.loads(path.read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            settings = {}
        except (OSError, ValueError):
            raise ValueError('Cannot read private model settings; check data/runtime/model.json.') from None
        fields = ('base_url', 'api_key', 'model', 'api_type')
        if not isinstance(settings, dict) or any(not isinstance(settings.get(k, ''), str) for k in fields):
            raise ValueError('Private model settings must be an object with string values.')
        values = {k: os.environ.get('HUOYAN_LLM_' + k.upper(), settings.get(k, '')) for k in fields}
        # An explicit empty API key overrides the private file and disables model calls.
        return cls(values['base_url'], values['api_key'], values['model'],
                   api_type=values['api_type'] or 'chat_completions')

    @property
    def enabled(self):
        return bool(self.base_url and self.api_key and self.model)

    def chat(self, system, user, max_tokens=400, timeout=None):
        self.last_call_started = False
        if not self.enabled:
            raise ValueError('Model is not configured.')
        if self.api_type == 'responses':
            # Responses budgets include reasoning tokens; tiny legacy limits can truncate all answer text.
            payload = {'model': self.model, 'instructions': system, 'input': user,
                       'max_output_tokens': max(4096, max_tokens), 'store': False}
            endpoint = 'responses'
        else:
            # Chat-completions limits cap visible text; stay within common provider limits for long-form requests.
            payload = {"model": self.model, "temperature": 0, "max_tokens": min(max_tokens, 4000),
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
            endpoint = 'chat/completions'
        body = json.dumps(payload).encode()
        request = urllib.request.Request(f"{self.base_url}/{endpoint}", data=body, method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"})
        self.last_call_started = True
        with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
            data = json.loads(response.read())
        if not isinstance(data, dict):
            raise ValueError('Invalid model response.')
        if self.api_type == 'responses':
            if data.get('error') or data.get('status') != 'completed':
                raise ValueError('Model response did not complete.')
            parts = []
            for item in data.get('output') or []:
                if not isinstance(item, dict) or item.get('type') != 'message' or item.get('role') != 'assistant':
                    continue
                for content in item.get('content') or []:
                    if not isinstance(content, dict):
                        continue
                    if content.get('type') == 'refusal':
                        raise ValueError('Model refused the request.')
                    if content.get('type') == 'output_text' and isinstance(content.get('text'), str):
                        parts.append(content['text'])
            text = '\n'.join(parts)
        else:
            try:
                text = data['choices'][0]['message']['content']
            except (KeyError, IndexError, TypeError):
                raise ValueError('Invalid chat completion response.') from None
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Model response contains no answer text.')
        return text.strip()

    def classify(self, text, intents):
        system = ("你是年报问答的意图分类器。只输出 JSON，例如 {\"intents\": [\"cash\"]}。可选意图："
                  + "；".join(f"{k}={v}" for k, v in intents.items()) + "。最多 3 个，按相关度排序。")
        reply = self.chat(system, text, max_tokens=80)
        match = re.search(r"\{.*\}", reply, re.S)
        data = json.loads(match.group()) if match else {}
        return [i for i in data.get("intents", []) if i in intents][:3]

    def summarise(self, question, lines):
        system = ("你是谨慎的财报解读助手。只能使用用户提供的事实行，用 2 到 3 句通俗中文回答问题。"
                  "先给明确结论再说理由，透过数字讲清经营含义；不要把问题留给提问者，不要写“请核实/建议查阅”。不得引入任何新的数字，不预测股价或给买卖建议，不下造假结论。证据不足时说明这对结论意味着什么。")
        facts = "\n".join(f"[{l['tag']}] {l['text']}" for l in lines)
        return self.chat(system, f"问题：{question}\n事实：\n{facts}", max_tokens=300)
