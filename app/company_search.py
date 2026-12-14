"""Shared search keys for public issuers and saved report metadata."""

import re
from functools import lru_cache
from unicodedata import normalize

from pypinyin import Style, lazy_pinyin


def search_text(value):
    return normalize('NFKC', value or '').strip().lower()


def initials_query(value):
    key = re.sub(r'\s+', '', search_text(value))
    return key if re.fullmatch(r'[a-z][a-z0-9]*', key) else ''


@lru_cache(maxsize=16384)
def company_initials(name):
    name = re.sub(r'^(?:\*?sst|\*?st|\*?s)\s*', '', search_text(name))
    key = ''.join(lazy_pinyin(name, style=Style.FIRST_LETTER))
    return re.sub(r'[^a-z0-9]', '', key)
