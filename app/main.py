import io
import csv
import json
import logging
import os
import re
import sqlite3
import urllib.error
from collections import deque
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from httpx import HTTPError
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pypdf import PdfReader
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core import UNITS, analyze_report
from app.demo import demo_report
from app.ledger import present
from app.automatic import analyze_automatically, VERSION as AUTOMATIC_VERSION
from app.preview import render_page
from app.table_layout import MAX_TABLES, extract_page_tables
from app.diagnosis import diagnose, VERSION as DIAGNOSIS_VERSION
from app.diagnosis_demo import diagnosis_demo
from app.profile import profile, VERSION as PROFILE_VERSION
from app.compare import compare
from app.bridge import build_bridge, summary as bridge_summary, VERSION as BRIDGE_VERSION
from app.changes import changes as change_ledger, find_prior
from app.claims import check_claim
from app.narrative import narrative
from app.llm import LLM
from app.agentarts import AgentArts
from app.review import local_review, ReviewService, ReviewLimit
from app.analyst import AnalystService, AnalystLimit, analysis_for
from app.interim_ai import reading_key, run_interim_model
from app.investment_context import case_from_reading, later_focus, recent_disclosures
from app.interim_claims import check_interim_claim
from app.interim_diagnosis import interim_diagnosis
from app.reading_summary import reading_summary
from app.cycle_reading import cycle_reading, evidence_ledger
from app import industry_chain
from app.market import CHINA as market_timezone, Market, MarketUnavailable, YEARS, belongs, disclosure_row, download_annual, report_signals
from app.catalog import Catalog, KINDS
from app import market_facts, market_screen
from app.company_search import company_initials
from app.listing_sources import ListingScreen, closing_value, quote_day
from app.public_company import lookup_public_profile
from app.product_review import product_review
from app.industry_evidence import capacity_trend
from app.operations import operations_review
from app.business_evidence import forensic_review
from app.annual_evidence import annual_evidence
from app.long_review import long_review
from app.report_question import answer_report, retrieve_question
from app.question_research import question_research
from app.reading_ranker import current_weights, topics_for
from app.filing_verification import ORDER as FILING_ORDER, check_filing, filing_ref, identity, select_companion, select_filing
from app.ocr import scan_pages, SCAN_LIMIT
from app.periodic import assess as assess_interim, extract as extract_interim, headline as interim_headline, product_signals, product_contributions, VERSION as INTERIM_VERSION
from app.periodic import missing_trend_bases, trend_bases
from decimal import Decimal
from fastapi import Path as PathParam

ROOT = Path(__file__).resolve().parent.parent
APP_VERSION = '0.8.1'
LIMIT = 12 * 1024 * 1024
LABELS = {"mismatch": "待复核差异", "consistent": "规则内一致", "insufficient": "证据不足", "not_comparable": "口径不可比"}
KEEP_SOURCE = object()


class Metric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=100)
    current: str = Field(max_length=60)
    previous: str = Field(max_length=60)
    unit: Literal["元", "万元", "亿元"]
    scope: str = Field(max_length=100)
    period: str = Field(max_length=100)
    confirmed: bool
    evidence_id: str = Field(max_length=80)
    current_quote: str = Field(default="", max_length=4000)
    previous_quote: str = Field(default="", max_length=4000)
    previous_evidence_id: str = Field(default="", max_length=80)
    previous_period: str = Field(default="", max_length=100)
    paraphrase: str = Field(default="", max_length=2000)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    metric_id: str = Field(max_length=80)
    kind: Literal["growth", "direction", "amount"]
    stated: str = Field(max_length=60)
    scope: str = Field(max_length=100)
    period: str = Field(max_length=100)
    text: str = Field(min_length=1, max_length=4000)
    evidence_id: str = Field(max_length=80)
    unit: Literal["元", "万元", "亿元"] | None = None
    confirmed: bool = False
    paraphrase: str = Field(default="", max_length=2000)


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metrics: list[Metric] = Field(max_length=200)
    claims: list[Claim] = Field(max_length=200)


class ClaimText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=2, max_length=500)
    rules_only: bool = False


class SampleRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(min_length=1, max_length=4)

    @field_validator('ids')
    @classmethod
    def distinct_reports(cls, ids):
        if len(set(ids)) != len(ids) or any(not re.fullmatch('[a-f0-9]{32}', rid) for rid in ids):
            raise ValueError('请选择不同的报告。')
        return ids


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    consent: Literal[True]

    @field_validator('consent', mode='before')
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError('Explicit consent is required')
        return value


class FilingQuestion(ReviewRequest):
    text: str = Field(min_length=2, max_length=500)
    provider: str | None = Field(default=None, max_length=32)
    research: bool = Field(default=False, strict=True)


class PassageQuery(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=2, max_length=300)


class AnnualImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[0-9]{1,24}$")


def enrich(report, checked_case=None):
    # Derived from stored text and facts on every read, so older reports gain it without re-upload.
    if report.get("diagnosis"):
        report["narrative"] = narrative(report)
        report['review'] = local_review(report)
        report['analysis'] = analysis_for(report, checked_case)
    report.pop('ai_analysis', None)
    report['listing_risk'] = report_signals(report)
    return report


def extraction_input(report):
    if report.get("scan_preview"):
        return report | {"evidence": [e for e in report.get("evidence", []) if e.get("method") != "ocr"]}
    return report


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.owner = ""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, body TEXT NOT NULL, source BLOB, media TEXT, owner TEXT NOT NULL DEFAULT '')")
            if not any(col[1] == "owner" for col in db.execute("PRAGMA table_info(reports)")):
                db.execute("ALTER TABLE reports ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
            db.execute("CREATE INDEX IF NOT EXISTS reports_owner ON reports(owner)")
            db.execute("CREATE INDEX IF NOT EXISTS reports_disclosure ON reports(json_extract(body,'$.disclosure.id')) WHERE json_extract(body,'$.disclosure.id') IS NOT NULL")
            db.execute("CREATE INDEX IF NOT EXISTS reports_interim ON reports(json_extract(body,'$.interim.code'),json_extract(body,'$.interim.year')) WHERE json_extract(body,'$.interim.code') IS NOT NULL")
            db.execute("CREATE TABLE IF NOT EXISTS question_jobs (id TEXT PRIMARY KEY, report_id TEXT NOT NULL, owner TEXT NOT NULL, status TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS question_jobs_report ON question_jobs(owner,report_id,created_at)")

    def for_owner(self, owner):
        # Bind the scope to this handle so background jobs retain it after the request ends.
        scoped = object.__new__(type(self))
        scoped.path, scoped.owner = self.path, owner
        return scoped

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, rid):
        with self.connection() as db:
            row = db.execute("SELECT body FROM reports WHERE id=? AND owner=?", (rid, self.owner)).fetchone()
        if not row:
            raise HTTPException(404, "报告不存在。")
        return present(self.upgrade(json.loads(row[0])))

    def save(self, report, source=KEEP_SOURCE, media=None):
        if self.owner is None:
            raise HTTPException(428, "请刷新页面以启动个人工作台。")
        report = {k: v for k, v in report.items() if k not in ("ledger", "coverage", "ledger_version")}
        body = json.dumps(report, ensure_ascii=False)
        with self.connection() as db:
            if source is KEEP_SOURCE:
                updated = db.execute("INSERT INTO reports(id,body,owner) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
                                     "body=excluded.body WHERE reports.owner=excluded.owner", (report["id"], body, self.owner))
            else:
                updated = db.execute("INSERT INTO reports(id,body,source,media,owner) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                                     "body=excluded.body,source=excluded.source,media=excluded.media WHERE reports.owner=excluded.owner",
                                     (report["id"], body, source, media, self.owner))
            if not updated.rowcount:
                raise HTTPException(404, "报告不存在。")
        return present(report)

    def list(self):
        with self.connection() as db:
            rows = db.execute("SELECT body FROM reports WHERE owner=? ORDER BY rowid DESC", (self.owner,)).fetchall()
        return [summary(present(self.upgrade(json.loads(row[0])))) for row in rows]

    def imported_disclosures(self, ids):
        if not ids:
            return {}
        with self.connection() as db:
            return dict(db.execute("SELECT json_extract(body,'$.disclosure.id'), id FROM reports WHERE "
                                   "owner=? AND json_extract(body,'$.disclosure.id') IN (" + ",".join("?" for _ in ids) + ")", [self.owner, *ids]))

    def source(self, rid):
        with self.connection() as db:
            row = db.execute("SELECT source,media FROM reports WHERE id=? AND owner=?", (rid, self.owner)).fetchone()
        if not row:
            raise HTTPException(404, "报告不存在。")
        return row

    def set_analysis(self, rid, stored, *, interim=False):
        """Persist only the model analysis, without rewriting the rest of a possibly newer report body."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM reports WHERE id=? AND owner=?", (rid, self.owner)).fetchone()
            if not row:
                return
            body = json.loads(row[0])
            body['ai_interim' if interim else 'ai_analysis'] = stored
            db.execute("UPDATE reports SET body=? WHERE id=? AND owner=?", (json.dumps(body, ensure_ascii=False), rid, self.owner))

    def upgrade(self, report):
        changes = {}
        auto = report.get("automatic") or {}
        if report.get("evidence") and report.get("period_parser") != INTERIM_VERSION:
            inter = extract_interim(extraction_input(report) | {"profile": None})
            changes.update(period_parser=INTERIM_VERSION, interim=inter)
            if inter:
                changes.update(diagnosis=None, automatic=None, bridge=None, description="季报与半年报分开研读单季、累计与期末余额。")
        if (report.get("evidence") and not report.get("synthetic") and not (changes.get("interim") or report.get("interim")) and
                ((report.get("diagnosis") or {}).get("version") != DIAGNOSIS_VERSION or auto.get("version") != AUTOMATIC_VERSION)):
            updated = run_automatic(dict(report), refresh_profile=False)
            changes.update({k: updated[k] for k in ("automatic", "diagnosis", "description", "automatic_status", "bridge")})
        if (report.get("profile") or {}).get("version") != PROFILE_VERSION:
            changes["profile"] = profile(extraction_input(report))
        if "bridge" not in changes and report.get("diagnosis") and not report.get("interim") and (report.get("bridge") or {}).get("version") != BRIDGE_VERSION:
            changes["bridge"] = bridge_for(extraction_input(report))
        if changes:
            with self.connection() as db:
                # Merge derived fields only, preserving concurrent saved analysis and the original blob.
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT body FROM reports WHERE id=? AND owner=?", (report["id"], self.owner)).fetchone()
                if row:
                    current = json.loads(row[0])
                    current.update(changes)
                    db.execute("UPDATE reports SET body=? WHERE id=? AND owner=?", (json.dumps(current, ensure_ascii=False), report["id"], self.owner))
                    return current
            report.update(changes)
        return report

    def full(self):
        with self.connection() as db:
            rows = db.execute("SELECT body FROM reports WHERE owner=? ORDER BY rowid DESC", (self.owner,)).fetchall()
        return [self.upgrade(json.loads(row[0])) for row in rows]

    def related_interims(self, item):
        if not item.get("code"):
            return []
        with self.connection() as db:
            stale = db.execute("SELECT body FROM reports WHERE owner=? AND json_extract(body,'$.period_parser') IS NOT ? "
                               "AND json_extract(body,'$.synthetic') IS NOT 1", (self.owner, INTERIM_VERSION)).fetchall()
        for (body,) in stale:
            self.upgrade(json.loads(body))
        with self.connection() as db:
            rows = db.execute("""SELECT id, json_extract(body,'$.interim'),
                                  CASE WHEN json_extract(body,'$.interim.half_year')=1 THEN json_extract(body,'$.evidence') END
                                  FROM reports
                              WHERE owner=? AND coalesce(CASE WHEN json_extract(body,'$.disclosure.kind') IN ('q1','h1','q3')
                                  THEN json_extract(body,'$.disclosure.code') END, json_extract(body,'$.interim.code'))=?
                                AND (json_extract(body,'$.interim.year')=? OR
                                    (json_extract(body,'$.interim.year')=? AND json_extract(body,'$.interim.quarter')=?))
                                AND json_extract(body,'$.synthetic') IS NOT 1""",
                              (self.owner, item["code"], item["year"], item['year'] - 1, item['quarter'])).fetchall()
        return [{"id": rid, "interim": json.loads(data) | {"code": item["code"]}, "evidence": json.loads(evidence) if evidence else []}
                for rid, data, evidence in rows if data]

    def company_context(self, code, since, *, annual_only=False):
        if not code:
            return []
        with self.connection() as db:
            rows = db.execute("""SELECT body FROM reports WHERE owner=? AND
                coalesce(json_extract(body,'$.disclosure.code'),json_extract(body,'$.interim.code'),json_extract(body,'$.profile.code.value'))=?
                AND (json_extract(body,'$.interim.half_year')=1 OR json_extract(body,'$.interim') IS NULL)
                AND CAST(coalesce(json_extract(body,'$.interim.year'),json_extract(body,'$.profile.year.value'),json_extract(body,'$.disclosure.year')) AS INTEGER)>=?
                AND (?=0 OR (json_extract(body,'$.interim') IS NULL AND CAST(json_extract(body,'$.profile.year.value') AS INTEGER)=?))
                AND json_extract(body,'$.synthetic') IS NOT 1 ORDER BY rowid DESC""", (self.owner, code, since, annual_only, since)).fetchall()
        return [json.loads(body) for (body,) in rows]

    def delete(self, rid):
        with self.connection() as db:
            db.execute("DELETE FROM question_jobs WHERE report_id=? AND owner=?", (rid, self.owner))
            cursor = db.execute("DELETE FROM reports WHERE id=? AND owner=?", (rid, self.owner))
            if not cursor.rowcount:
                raise HTTPException(404, "报告不存在或已删除。")

    def start_question_job(self, rid, text, research):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM question_jobs WHERE report_id=? AND owner=? AND status IN ('queued','running') ORDER BY created_at DESC LIMIT 1",
                             (rid, self.owner)).fetchone()
            if row:
                active = json.loads(row[0])
                if active['question'] != text or active['research'] != research:
                    raise HTTPException(409, "这份报告已有观点验真正在进行，请稍后回来查看结果。")
                return active, False
            db.execute("DELETE FROM question_jobs WHERE report_id=? AND owner=?", (rid, self.owner))
            job = {'id': uuid4().hex, 'status': 'queued', 'question': text, 'research': research,
                   'result': None, 'created_at': now(), 'updated_at': now()}
            db.execute("INSERT INTO question_jobs(id,report_id,owner,status,body,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                       (job['id'], rid, self.owner, job['status'], json.dumps(job, ensure_ascii=False), job['created_at'], job['updated_at']))
            return job, True

    def get_question_job(self, rid, jid):
        with self.connection() as db:
            row = db.execute("SELECT body FROM question_jobs WHERE report_id=? AND id=? AND owner=?",
                             (rid, jid, self.owner)).fetchone()
        if not row:
            raise HTTPException(404, "观点验真任务不存在。")
        return json.loads(row[0])

    def latest_question_job(self, rid):
        with self.connection() as db:
            row = db.execute("SELECT body FROM question_jobs WHERE report_id=? AND owner=? ORDER BY created_at DESC LIMIT 1",
                             (rid, self.owner)).fetchone()
        return json.loads(row[0]) if row else {'status': 'idle'}

    def update_question_job(self, jid, status, result=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM question_jobs WHERE id=? AND owner=?", (jid, self.owner)).fetchone()
            if not row:
                return
            job = json.loads(row[0])
            job.update(status=status, updated_at=now())
            if result is not None:
                job['result'] = result
            db.execute("UPDATE question_jobs SET status=?,body=?,updated_at=? WHERE id=? AND owner=?",
                       (status, json.dumps(job, ensure_ascii=False), job['updated_at'], jid, self.owner))



def tracking_facts(period, report_id):
    facts = {}
    for section, keys in [('cumulative', ('revenue', 'profit', 'deducted_profit', 'cashflow', 'cost')),
                          ('balance', ('inventory', 'receivables'))]:
        for key in keys:
            row = period.get(section, {}).get(key)
            if not row:
                continue
            fields = ('value', 'previous', 'yoy', 'yoy_na') if section == 'cumulative' else ('value',)
            facts[key] = {field: row.get(field) for field in fields}
            source = next((ref for ref in row.get('sources', []) if ref.get('report_id') == report_id), None)
            if source:
                facts[key].update(page=source.get('page'), evidence_id=source.get('evidence_id'))
    return facts


def summary(report):
    # Library rows stay light: no page text, but enough facts for cards and comparison.
    d = report.get("diagnosis")
    out = {k: v for k, v in report.items() if k not in ("evidence", "metrics", "claims", "findings", "ledger", "coverage", "automatic", "diagnosis", "bridge", "interim", "ai_analysis", "ai_interim")}
    if report.get("interim"):
        period = report["interim"]
        out["interim"] = {k: period[k] for k in ("year", "quarter", "half_year", "code", "name")}
        out["interim"]["headline"] = interim_headline(period)
        out["interim"]["tracking"] = tracking_facts(period, report['id'])
        out["interim"]["risky"] = period["risky"]
    out["bridge"] = bridge_summary(report.get("bridge"))
    if d:
        out["diagnosis"] = {k: d.get(k) for k in ("attention_count", "decided_count", "extracted_count", "fact_count", "version")}
        out["diagnosis"]["facts"] = [{k: f.get(k) for k in ("id", "label", "current", "previous", "unit", "page", "evidence_id", "period", "previous_period", "status", "disclosed_not_applicable")} for f in d.get("facts", [])]
        out["diagnosis"]["indicators"] = d.get("indicators", [])
        out["diagnosis"]["signals"] = [{"id": c["id"], "title": c["title"], "status": c["status"]} for c in d.get("cards", [])]
    out["automatic"] = bool(report.get("automatic"))
    out["has_diagnosis"] = bool(d)
    names = [
        (report.get('disclosure') or {}).get('name'),
        (report.get('interim') or {}).get('name'),
        ((report.get('profile') or {}).get('short_name') or {}).get('value'),
    ]
    # Uploaded filenames are only a fallback when the company name was not extracted.
    out['search_initials'] = list(dict.fromkeys(key for name in (list(filter(None, names)) or [report.get('name')])
                                               if (key := company_initials(name))))
    return out


def now():
    return datetime.now(timezone.utc).isoformat()


def parse_upload(data, filename):
    suffix = Path(filename).suffix.lower()
    evidence = []
    scan = []
    scan_indexes = []
    if suffix == ".txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(422, "TXT 请使用 UTF-8 编码。")
        if len(text) > 2_000_000:
            raise HTTPException(413, "提取文字过长，请拆分文档。")
        # TXT uses numbered text segments, not fabricated PDF page numbers.
        for start in range(0, len(text), 6000):
            if text[start:start + 6000].strip():
                evidence.append({"id": f"e{len(evidence) + 1}", "page": len(evidence) + 1,
                                 "section": "上传文本 / 文本段落", "text": text[start:start + 6000]})
        pages = len(evidence)
    else:
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "文件内容不是有效 PDF。")
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise HTTPException(422, "暂不支持加密 PDF，请使用已解密的公开资料。")
            pages = len(reader.pages)
            if pages > 500:
                raise HTTPException(413, "本地版最多支持 500 页 PDF，请拆分文件。")
            count = 0
            for index, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                count += len(text)
                if count > 2_000_000:
                    raise HTTPException(413, "提取文字过长，请拆分文档。")
                if text.strip():
                    evidence.append({"id": f"p{index + 1}", "page": index + 1, "section": "上传 PDF / 页内原文", "text": text})
                elif len(scan_indexes) < SCAN_LIMIT:
                    scan_indexes.append(index + 1)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "无法解析此 PDF，请确认文件完整且包含可选中的文字。")
    if scan_indexes:
        scan = scan_pages(data, scan_indexes)
        if not scan and not evidence:
            raise HTTPException(422, "读不到可用文字。扫描件的本地 OCR 未识别成功，请用交易所文字版或原件核对。")
        evidence.extend({k: v for k, v in e.items() if k != 'candidates'} for e in scan)
        evidence.sort(key=lambda e: e['page'])
    if not evidence:
        raise HTTPException(422, "没有提取到文字，请检查文件内容。")
    report = {"id": uuid4().hex, "name": Path(filename).stem[:150], "company": "用户上传", "year": "待确认",
            "synthetic": False, "pages": pages, "filename": Path(filename).name[:180], "description": "原文已提取。请人工录入并确认指标、期间、口径与陈述；不会自动猜测财务数字。",
            "metrics": [], "claims": [], "evidence": evidence, "findings": [], "status": "ready", "created_at": now(),
            "source_type": "txt" if suffix == ".txt" else "pdf"}
    if scan_indexes:
        report['scan_preview'] = {'checked': len(scan_indexes), 'recognized': len(scan)}
    if scan:
        report['ocr_candidates'] = [row | {'page': e['page'], 'evidence_id': e['id']}
                                    for e in scan for row in e.get('candidates', [])]
    return run_automatic(report)


def run_automatic(report, refresh_profile=True):
    analysis_input = extraction_input(report)
    report["period_parser"] = INTERIM_VERSION
    report["interim"] = extract_interim(analysis_input | {"profile": None} if refresh_profile else analysis_input)
    if report["interim"]:
        report.update(automatic=None, diagnosis=None, bridge=None, description="季报与半年报分开研读单季、累计与期末余额。")
        if refresh_profile:
            report["profile"] = profile(analysis_input)
        return report
    report["automatic"] = analyze_automatically(analysis_input) | {"analyzed_at": now()}
    report["diagnosis"] = diagnose(analysis_input) | {"analyzed_at": now()}
    report["description"] = ("合成经营诊断演示，全部数据与解释均为自拟。" if report.get("synthetic") else "") + "已自动生成经营诊断和表内同比初筛，无需手填。可能解释不等于已证实原因；缺项与不支持口径会明确说明。"
    report["automatic_status"] = "analyzed"
    if refresh_profile:
        report["profile"] = profile(analysis_input)
    report["bridge"] = bridge_for(analysis_input | {"diagnosis": report["diagnosis"]}) if analysis_input is not report else bridge_for(report)
    return report


def bridge_for(report):
    facts = {f["id"]: f for f in (report.get("diagnosis") or {}).get("facts", [])}

    def pair(key):
        f = facts.get(key) or {}
        if f.get("current") is None or f.get("previous") is None or f.get("unit") not in UNITS:
            return None
        return Decimal(f["current"]) * UNITS[f["unit"]], Decimal(f["previous"]) * UNITS[f["unit"]]
    return build_bridge(report, pair("total_profit"), pair("cashflow"))


def export_markdown(report, checked_case=None):
    report = present(report)
    lines = [f'# 火眼核查报告 · {report["name"]}', "", f'生成时间：{now()}',
             f'资料类型：{"合成演示样例，非真实企业" if report["synthetic"] else "用户上传资料"}',
             "", "## 使用边界", "自动初筛与人工核查分开列示，不构成审计、舞弊认定或投资建议。可选模型用于财报研判、问答与证据筛选。经营指标由火眼独立复算。",
             "同比容差：0.05 个百分点；金额容差：陈述单位的 0.01。仅支持人民币元、万元、亿元。", ""]
    auto = report.get("automatic")
    diagnosis = report.get("diagnosis")
    p = report.get("profile") or profile(report)
    val = lambda item: (item or {}).get("value") or "未识别"
    lines += ["## 报告概况", f'证券代码：{val(p["code"])}；证券简称：{val(p["short_name"])}；报告年度：{val(p["year"])}',
              f'审计意见：{val(p["audit"])}' + (f'（第 {p["audit"]["page"]} 页）' if p["audit"] else ""), p["notice"]]
    lines += [f'- {d["label"]}：{d["value"]}{d["unit"]}（第 {d["page"]} 页）' for d in p["disclosures"]]
    lines += [f'- 第{c["no"]}节 {c["title"]}：第 {c["page"]} 页' for c in p["chapters"]] + [""]
    if diagnosis:
        n = narrative(report)
        a = analysis_for(report, checked_case)
        if checked_case:
            lines += ['## 经营判断', checked_case['scope'], checked_case['hypothesis'], checked_case['falsifier'], '']
            for check in checked_case['checks']:
                refs = ['本期：' + '、'.join(map(str, check['pages']))]
                if check['prior_pages']:
                    refs.append('上年报告：' + '、'.join(map(str, check['prior_pages'])))
                lines += ['### ' + check['test'], check['result'], check['limit'], '原文位置（' + '；'.join(refs) + '）', '']
        lines += ["## 一页结论", n["brief"]["headline"], *[f'- [{s["tag"]}] {s["text"]}' + (f'（第 {s["page"]} 页）' if s.get("page") else "") for s in n["brief"]["sentences"]],
                  n["brief"]["notice"], ""]
        if a:
            lines += [f'## 研判结论（{a["engine"]}）', f'**{a["headline"]}**', ""]
            for t in a["topics"]:
                lines += [f'### {t["title"]}', t["verdict"], *[f'- {x}' for x in t["analysis"]],
                          *[f'- 依据[{e["tag"]}]：{e["text"]}' + (f'（第 {e["page"]} 页）' if e.get("page") else "") for e in t["evidence"]], ""]
            if verification := a.get('filing_verification'):
                lines += ['### 后续财报复核', verification['note']]
                if filing := verification.get('filing'):
                    lines.append(f'[{filing["label"]}]({filing["url"]}) · {filing["date"]} 披露')
                for item in verification.get('continuity', []):
                    lines.append(f'- 趋势对照：{item["label"]}{item["conclusion"]}。')
                for f in verification['facts']:
                    change = (f'（{f["change"]}{" 个百分点" if f["unit"] == "%" else "%"}）'
                              if f['change'] is not None else f'（金额差 {f["amount_change"]} 元）' if f.get('amount_change') is not None else '')
                    lines.append(f'- {f["scope"]}{f["label"]}：{f["current"]} {f["unit"]}，{f["comparison"]}{f["direction"]}{change}；原文第 {f["page"]} 页')
                lines.append('')
            semantic = a.get('semantic')
            if semantic:
                lines += ['### 正文与附注研读', semantic['note'], '']
                for item in semantic['disclosures']:
                    lines += [f'#### {item["title"]}', f'- 系统解读：{item["reading"]}',
                              f'- 公司原话（第 {item["page"]} 页/段）：{item["quote"]}',
                              '摘录位置已校验，公司解释未经独立证实。', '']
            lines += [a["notice"], ""]
        if n["explanations"]:
            verdicts = {"consistent": "与数据吻合", "partial": "只解释了一部分", "contradicted": "与数据方向相反", "unverifiable": "无法核对"}
            lines += ["## 管理层解释核对", n["notice"]]
            lines += [f'- {e["label"]}（第 {e["page"]} 页）：“主要系{e["reason"]}” → {verdicts[e["verdict"]]}。{e["detail"]}' for e in n["explanations"]] + [""]
        states = {"attention": "关注信号", "observed": "未触发本项规则", "insufficient": "暂不判断"}
        facts = {f["id"]: f for f in diagnosis["facts"]}
        lines += ["## 经营诊断", diagnosis["notice"], diagnosis["summary"], diagnosis["method"],
                  f'规则版本：{diagnosis["version"]}；来源 SHA-256：{diagnosis["source_fingerprint"]}', ""]
        for item in diagnosis["indicators"]:
            lines += [f'- {item["label"]}：{item["previous"] or "未识别"}% → {item["current"] or "未识别"}%；{item["formula"]}']
        for card in diagnosis["cards"]:
            lines += ["", f'### {card["title"]} · {states[card["status"]]}', card["conclusion"],
                      *card["formulas"], "输入事实与原样摘录："]
            for key in card["fact_ids"]:
                f = facts[key]
                lines += [f'- {f["label"]}：{f["previous"] or "未识别"} → {f["current"] or "未识别"} {f["unit"] or ""}；期间 {f["period"] or "未识别"}；来源 {f["evidence_id"] or "未定位"} / 页或段 {f["page"] or "未定位"}',
                          f'  {f["quote"] or f["reason"]}']
        lines += ["", "### 原文调查线索（关键词检索，未验证因果）"]
        for lead in diagnosis["leads"]:
            lines += [f'- {"、".join(lead["terms"])} · {lead["evidence_id"]} / 页或段 {lead["page"]}', lead["quote"]]
        lines += ["", "### 未覆盖与限制", *[f'- {t}' for t in diagnosis["limitations"]], ""]
    bridge = report.get("bridge") or {}
    if bridge.get("status") == "balanced":
        yi = lambda v: f"{Decimal(v) / Decimal(100000000):.2f} 亿元"
        lines += ["## 利润→现金对账单", bridge["notice"],
                  f'来源：现金流量表补充资料，第 {bridge["page"]} 页；两期勾稽残差 {bridge["residual"]["current"]} / {bridge["residual"]["previous"]} 元。',
                  f'- 净利润：{yi(bridge["net_profit"]["current"])}']
        lines += [f'- {g["label"]}：{yi(g["current"])}' for g in bridge["groups"]]
        lines += [f'- 经营活动现金流量净额：{yi(bridge["total"]["current"])}', ""]
        lines += [f'- {i["title"]}：{i["body"]}' for i in bridge["insights"]] + [""]
    elif bridge:
        lines += ["## 利润→现金对账单", f'未生成：{bridge.get("reason")}', ""]
    if auto:
        lines += ["## 自动初筛结果（无需人工录入）", auto["notice"],
                  f'版本：{auto["version"]}；时间：{auto.get("analyzed_at", "")}；已提取 {auto["extracted_count"]}/3 项，已判断 {auto["decided_count"]}/3 项。',
                  f'来源文字摘要 SHA-256：{auto["source_fingerprint"]}', ""]
        for item in auto["items"]:
            value = lambda key: item[key] if item[key] is not None else "未识别"
            stated = "不适用" if item.get("disclosed_not_applicable") else (
                f'{item["stated_growth"]}%' if item["stated_growth"] is not None else "未识别")
            actual = f'{item["actual_growth"]}%' if item["actual_growth"] is not None else "不作判断"
            lines += [f'### {item["label"]} · {LABELS[item["status"]]}',
                      f'本期：{value("current")}；比较期：{value("previous")}；单位：{value("unit")}',
                      f'期间：{value("period")} / {value("previous_period")}；基期选取：{value("baseline")}',
                      f'表内披露同比：{stated}；规则复算：{actual}',
                      f'计算：{item["formula"]}', f'原因：{item["reason"]}',
                      f'来源：{item["evidence_id"] or "未定位"} · {"文本段" if report.get("source_type") == "txt" else "PDF物理页"} {item["page"] or "未定位"}',
                      "原样摘录：", item["quote"] or "未识别到支持的原文表格。", ""]
            if item.get("continuation_evidence_id"):
                lines += [f'原文续页：{item["continuation_evidence_id"]} · PDF物理页 {item["continuation_page"]}',
                          item["continuation_quote"], ""]
        lines += ["## 高级：人工录入核查（与自动初筛独立）", ""]
    coverage = report["coverage"]
    lines += ["## 核查覆盖范围", f'已录入 {coverage["entered_claims"]} 条陈述；执行 {coverage["checked_claims"]} 条，其中 {coverage["decided_claims"]} 条形成一致或差异判断。',
              f'已引用 {coverage["referenced_segments"]} / {coverage["extracted_segments"]} 个已提取片段；就绪事实 {coverage["ready_facts"]} / {coverage["total_facts"]}。',
              coverage["notice"], "", "## 事实账本", f'校验版本：{report["ledger_version"]}', ""]
    roles = {"current": "本期金额", "previous": "上期金额", "statement": "披露陈述"}
    for fact in report["ledger"]:
        loc = fact["source_location"]
        kind = {"txt": "文本段", "pdf": "PDF物理页", "synthetic": "合成页码"}
        position = f'{kind.get(loc["kind"], "来源页")} {loc["index"]} · {loc["section"]}' if loc else "来源缺失"
        lines += [f'### {fact["id"]} · {roles[fact["role"]]}',
                  f'原文绑定值（人工录入）：{fact["raw_value"]} {fact["unit"] or ""}',
                  f'人民币标准化（计算值，元）：{fact["normalized_cny"] if fact["normalized_cny"] is not None else "不适用"}',
                  f'期间 / 范围：{fact["period"]} / {fact["scope"]}',
                  f'来源：{fact["evidence_id"]} · {position}',
                  f'摘录匹配：{fact["quote_matched"]}；数值/方向出现：{fact["value_present"]}；人工确认：{fact["human_confirmed"]}',
                  f'状态：{"就绪（非语义自动认证）" if fact["ready"] else "；".join(fact["issues"])}',
                  "原文摘录：", fact["quote"] or "（未填写）", "人工解释（非原文，不参与计算）：", fact["paraphrase"] or "（未填写）", ""]
    evidence = {e["id"]: e for e in report["evidence"]}
    if not report["findings"]:
        lines += ["尚未执行人工录入核查；不影响上方自动初筛结果与数据导出。" if auto else "尚未执行核查，无核查结论。", ""]
    for index, finding in enumerate(report["findings"], 1):
        lines += [f'## {index}. {LABELS[finding["status"]]} · {finding["rule"]}',
                  finding["claim"]["text"], "", f'原因：{finding["reason"]}',
                  f'计算：{finding["formula"]}', f'规则版本：{finding["rule_version"]}；来源类型：规则计算',
                  f'输入事实：{", ".join(finding["fact_ids"])}', ""]
        for eid in finding["evidence_ids"]:
            item = evidence[eid]
            location = "段" if report.get("source_type") == "txt" else "页"
            lines += [f'### 证据 {eid} · 第 {item["page"]} {location} · {item["section"]}', item["text"], ""]
    return "\n".join(lines)


def export_csv(report):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["指标", "本期金额", "比较期金额", "单位", "本期期间", "基期期间", "比较期口径",
                     "披露同比(%)", "复算同比(%)", "状态", "原因", "证据ID", "物理页或段号", "原文摘录", "确认状态"])
    for item in report.get("automatic", {}).get("items", []):
        row = [item[k] for k in ("label", "current", "previous", "unit", "period", "previous_period", "baseline",
                                "stated_growth", "actual_growth")]
        row += [LABELS[item["status"]], item["reason"], item["evidence_id"], item["page"], item["quote"], "自动初筛，未经人工确认"]
        # Neutralize spreadsheet formulas from arbitrary uploaded source excerpts.
        writer.writerow([("'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value)
                         if isinstance(value, str) and not value.replace("-", "", 1).replace(".", "", 1).isdigit() else value for value in row])
    return "\ufeff" + output.getvalue()


def create_app(db_path=None, *, catalog_path=None, guest_workspaces=False, web_root=None):
    app = FastAPI(title="火眼 · 财报经营诊断与核查", version=APP_VERSION)
    database = Store(db_path or ROOT / "data/runtime/reports.db")
    llm = LLM.from_env()
    agentarts = AgentArts.from_env()
    agentarts_gateway_verified = agentarts.configured and os.getenv('HUOYAN_AGENTARTS_GATEWAY_VERIFIED') == '1'
    analysis_model = agentarts if agentarts.configured else llm
    analysis_configured = agentarts.configured or llm.enabled
    question_provider = 'agentarts'
    question_configured = agentarts.configured
    reviews = ReviewService()
    analysts = AnalystService()
    market = Market()
    listing_screen = ListingScreen(market, parse_upload)
    catalog = Catalog(catalog_path or ROOT / "data/runtime/catalog.db")
    market_facts.prepare(catalog)
    import_lock = Lock()
    company_brief_slots = BoundedSemaphore(2)
    trend_slots = BoundedSemaphore(2)
    chain_slot = BoundedSemaphore(1)
    public_research_slots = BoundedSemaphore(2)
    company_brief_cache = {}
    company_brief_lock = Lock()
    public_brief_cache = {}
    question_slots = BoundedSemaphore(2)
    table_slots = BoundedSemaphore(2)
    question_lock = Lock()
    question_calls = deque()
    question_jobs_lock = Lock()
    running_question_jobs = set()

    def request_store(request: Request):
        if not guest_workspaces:
            return database
        return database.for_owner(request.scope.get("huoyan.guest_owner"))

    workspace = Depends(request_store)

    def verification_for(job, report, candidate, companion, store):
        if not candidate:
            return None
        def read_official(row):
            if rid := store.imported_disclosures([row['id']]).get(row['id']):
                return store.get(rid)
            return parse_upload(download_annual(row), 'official-filing.pdf')

        verification = check_filing(report, candidate, read_official, companion=companion)
        focus = set(later_focus(report))
        verification['facts'] = [fact for fact in verification['facts'] if fact['key'] in focus]
        if not verification['facts']:
            return None
        labels = {fact['label'] for fact in verification['facts']}
        verification['continuity'] = [item for item in verification['continuity'] if item['label'] in labels]
        analysts.verified(job, verification)
        return verification

    def supplemental_pair(report):
        candidate = select_filing(report, catalog) if later_focus(report) else None
        return candidate, select_companion(report, candidate, catalog) if candidate else None

    def refresh_available(report, result):
        if not result:
            return False
        if analysis_configured and result.get('agentarts_runtime', '') != agentarts.cache_id:
            return True
        context = result.get('market_context') or {}
        if context.get('as_of') and context['as_of'] != datetime.now(market_timezone).date().isoformat():
            return True
        candidate, companion = supplemental_pair(report)
        current_docs = [filing_ref(candidate), filing_ref(companion)]
        return result.get('supplemental_docs', current_docs) != current_docs

    def run_reading(engine, report, kind, verify, docs):
        if agentarts.configured:
            model, verification = agentarts.bound(kind, verify)
        else:
            model, verification = llm, verify()
        result, key = engine(report, model, verification, market_context=recent_disclosures(report, market))
        if key:
            result['supplemental_docs'] = [filing_ref(row) for row in docs]
            if agentarts.configured:
                result.update(provider='agentarts', model=model.model, agentarts_runtime=agentarts.cache_id)
            elif getattr(model, 'model', None):
                result.update(provider='direct', model=model.model)
        return result, key

    def save_reading(store, rid, result, key, *, interim=False):
        store.set_analysis(rid, {'key': key, 'result': result}, interim=interim)
        if result.get('provider') == 'agentarts':
            agentarts.connected = True

    def compare_prior_period(report, view, related, *, fetch_prior=False):
        if report.get('synthetic') or not missing_trend_bases(view):
            return None
        prior_year = view['year'] - 1
        local = [entry['interim'] for entry in related if entry['interim']['year'] == prior_year
                 and entry['interim']['quarter'] == view['quarter']]
        if local:
            if len(local) != 1:
                return {'status': 'conflict'}
            return trend_bases(view, local[0])
        kind = {1: 'q1', 2: 'h1', 3: 'q3'}.get(view['quarter'])
        if not kind or report.get('source_type') != 'pdf' or not re.fullmatch(r'\d{6}', view['code']):
            return {'status': 'not_available'}
        candidates = [row for row in catalog.companions(view['code'], prior_year) if row['kind'] == kind]
        if len(candidates) != 1:
            return {'status': 'conflict' if candidates else 'not_available'}
        row = candidates[0]
        current = catalog.companions(view['code'], view['year'])
        if any(item['issuer'] != row['issuer'] for item in current):
            return {'status': 'conflict'}
        prior = catalog.cached_trend_period(row['id'], INTERIM_VERSION)
        if prior is None:
            if not fetch_prior:
                return {'status': 'pending'}
            if not trend_slots.acquire(blocking=False):
                return {'status': 'unavailable'}
            try:
                parsed = parse_upload(download_annual(row), 'official-filing.pdf')
                prior = parsed.get('interim')
                if (not prior or prior['code'] not in (row['code'], row['disclosed_code'])
                        or prior['year'] != prior_year or prior['quarter'] != view['quarter']
                        or prior['half_year'] != view['half_year'] or prior['risky']):
                    return {'status': 'conflict'}
                prior = prior | {'code': row['code']}
                if prior['direct'] or prior['cumulative']:
                    catalog.cache_trend_period(row['id'], INTERIM_VERSION, prior)
            except (MarketUnavailable, HTTPException):
                return {'status': 'unavailable'}
            finally:
                trend_slots.release()
        return trend_bases(view, prior, official=row)

    def readout(report, store, *, fetch_prior=False):
        result = prepare_readout(report, store, fetch_prior=fetch_prior)
        public = market_facts.matched_filing(catalog, identity(result), result.get('disclosure'))
        ledger = evidence_ledger(result, public)
        if ledger:
            result['evidence_ledger'] = dict(rows=ledger, url=public['url'] if public else None,
                                             date=public['date'] if public else None,
                                             notice=json.loads(public['notice']) if public else {},
                                             different_version=bool(public and result.get('disclosure') and not public['same_document']))
        return result

    def prepare_readout(report, store, *, fetch_prior=False):
        interim_ai = report.pop('ai_interim', None)
        report['listing_risk'] = report_signals(report)
        report['question_model_configured'] = question_configured
        report['question_model_provider'] = question_provider
        info = dict((report.get('profile') or {}).get('company_brief', {}))
        report['company_brief'] = info
        if item := report.get("interim"):
            report.pop("ai_analysis", None)
            disclosure = report.get("disclosure") or {}
            if disclosure.get("kind") in ("q1", "h1", "q3") and disclosure.get("code"):
                # Import has verified the legacy cover code against the issuer's catalog entry.
                item = item | {"code": disclosure["code"]}
            related = store.related_interims(item)
            context = []
            if item['code'] and len(info) < 3:
                context = store.company_context(item['code'], item['year'] - 2)
            elif item['code'] and item['quarter'] == 3 and not item['risky']:
                context = store.company_context(item['code'], item['year'] - 1, annual_only=True)
            view = assess_interim(report | {"interim": item}, related, annuals=context)
            if comparisons := compare_prior_period(report, view, related, fetch_prior=fetch_prior):
                view['trend_bases'] = comparisons
            if len(info) < 3 and item['code']:
                def period_order(r):
                    i, p = r.get('interim') or {}, r.get('profile') or {}
                    return (int(i.get('year') or (p.get('year') or {}).get('value') or (r.get('disclosure') or {}).get('year') or 0),
                            i.get('quarter', 4))
                for source in sorted(context, key=period_order, reverse=True):
                    year, quarter = period_order(source)
                    if source['id'] == report['id'] or (year, quarter) > (item['year'], item['quarter']):
                        continue
                    p = source.get('profile') or {}
                    if p.get('version') != PROFILE_VERSION:
                        p = profile(extraction_input(source))
                    label = f'{year} 年' + ('半年报' if quarter == 2 else '年报')
                    for key, field in p.get('company_brief', {}).items():
                        info.setdefault(key, field | {'report_id': source['id'], 'period': label})
                    if len(info) == 3:
                        break
            view['diagnosis'] = interim_diagnosis(view)
            companions = [r for r in catalog.companions(item["code"], item["year"]) if
                          {"q1": 1, "h1": 2, "q3": 3}[r["kind"]] in view["missing"]] if item["code"] else []
            view["official_companions"] = [{k: row[k] for k in ("id", "kind", "title", "date", "url")} for row in companions]
            saved = interim_ai if isinstance(interim_ai, dict) else {}
            view['ai'] = {'result': saved.get('result') if saved.get('key') == reading_key(view, analysis_model) else None,
                          'job': analysts.job('interim:' + report['id']), 'model_configured': analysis_configured}
            report["interim_view"] = view
            report['reading_summary'] = reading_summary(report)
            report['cycle_reading'] = cycle_reading(report)
            view['ai']['can_refresh'] = refresh_available(report, view['ai']['result'])
            return report
        checked_case = annual_case(report, store)
        report = enrich(report, checked_case)
        report['reading_summary'] = reading_summary(report)
        analysis = report.get('analysis') or {}
        if analysis:
            report['analysis_job'] = analysts.job(report['id'])
        if analysis.get('mode') == 'model':
            analysis['can_refresh'] = refresh_available(report, analysis)
        if report['cycle_reading'] and not guest_workspaces:
            report['industry_chain'] = industry_chain.build(report, catalog)
        return report

    def annual_case(report, store):
        products = []
        if report.get("diagnosis") and not report.get("synthetic"):
            facts = {f['id']: f for f in report['diagnosis']['facts']}
            gm = next((i for i in report['diagnosis']['indicators'] if i['id'] == 'gross_margin'), {})
            def pair(key):
                f = facts.get(key) or {}
                if f.get('current') is not None and f.get('previous') is not None and f.get('unit') in UNITS:
                    unit = UNITS[f['unit']]
                    return {'value': str(Decimal(f['current']) * unit), 'previous': str(Decimal(f['previous']) * unit),
                            'sources': [{'report_id': report['id'], 'page': f['page'], 'evidence_id': f['evidence_id']}]}
            revenue, cost = pair('statement_revenue'), pair('cost')
            products = product_signals(extraction_input(report), revenue, include_gains=True, limit=None)
            report['product_signals'] = [r for r in products if r['delta'] is not None and Decimal(r['delta']) < 0][:5]
            report['product_attribution'] = product_contributions(products, revenue, cost) if gm.get('change_pp') is not None else []
        code, year, _ = identity(report)
        previous = store.company_context(code, year - 1, annual_only=True) if code and year else ()
        report['cycle_reading'] = cycle_reading(report, previous, products=products)
        return case_from_reading(report['id'], report['cycle_reading'])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin != str(request.base_url).rstrip("/"):
            return Response("Cross-origin writes are disabled", status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.get("/api/status")
    def status():
        return {"version": APP_VERSION, "mode": "local", "workspace": "guest" if guest_workspaces else "local", "model_connected": False,
                "tracking_sync": not guest_workspaces,
                "semantic_extraction": {"configured": analysis_configured, "scope": "全文检索、限量正文与附注研读；引用校验，不写入已核实指标账本", "requires_consent": True},
                "model_configured": analysis_configured, "model_connection_note": "配置不代表实时连通；状态查询不调用模型。",
                "agentarts_configured": agentarts.configured, "agentarts_connected": agentarts.connected,
                "agentarts_gateway_verified": agentarts_gateway_verified,
                "ocr": {"page_limit": SCAN_LIMIT, "mode": "local_candidates"},
                "table_layout": {"mode": "local_page_candidates", "max_tables": MAX_TABLES},
                "storage": "SQLite 本机持久化", "rules": 3, "upload_limit_mb": 12,
                "automatic_extraction": "主要指标表与部分合并报表本地提取，未人工确认",
                "diagnosis": "6类经营信号，确定性规则与关键词调查线索，无因果或股价预测",
                "cash_bridge": "现金流量表补充资料自动勾稽", "claim_check": "观点验真：调用华为云 AgentArts 生成事实核对、反证与后续验证条件" if question_configured else "观点验真：华为云 AgentArts 未配置，暂不可生成 AI 结论", "change_ledger": "同公司跨年变化账本",
                "narrative": "一页结论、管理层解释核对、追问清单（规则生成）",
                "evidence_review": "本地自动补查；用户确认费用后可单次调用模型筛选原话，非因果验证",
                "analyst": "AI 分析师：确认后调用模型撰写研判并持久保存" if analysis_configured else "本地分析引擎：自动给出六个主题的结论与跟踪信号"}

    @app.get("/api/reports")
    def reports(store: Store = workspace):
        return store.list()

    @app.exception_handler(MarketUnavailable)
    async def market_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    def market_company(code):
        stock = market.company(code)
        if not stock:
            raise HTTPException(404, "披露目录里未查到该证券代码。")
        return stock

    @app.get("/api/market/stocks")
    def market_stocks(q: str = Query(default="", max_length=40), page: int = Query(default=1, ge=1, le=5000)):
        return market.stocks(q, page)

    @app.get('/api/market/screen')
    def screen_market(period: str = Query(default='', pattern=r'^(?:20[0-9]{2}Q[1-4])?$'),
                      q: str = Query(default='', max_length=40), industry: str = Query(default='', max_length=50),
                      board: Literal['sh', 'sz', 'bj', ''] = '', page: int = Query(default=1, ge=1, le=5000),
                      signal: Literal['', 'turn', 'slow', 'steady', 'cash', 'inventory', 'receivables', 'recovery',
                                      'loss', 'diverge', 'ahead'] = '', order: Literal['code', 'revenue', 'profit', 'gap'] = 'code'):
        return market_screen.screen(catalog, period, q, industry, board, signal, order, page)

    @app.get('/api/market/screen/{code}')
    def screen_company(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                       period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        result = market_screen.screen(catalog, period, code=code)
        if not result:
            raise HTTPException(404, '这家公司本期尚未匹配公开三表，或公告已更新。请先查阅原件。')
        return result

    @contextmanager
    def public_research():
        if guest_workspaces:
            raise HTTPException(403, '访客工作台不发起外部研究查询。')
        if not public_research_slots.acquire(blocking=False):
            raise HTTPException(429, '公开资料正在查询，请稍后再试。')
        try:
            yield
        finally:
            public_research_slots.release()

    @app.post('/api/market/annual-evidence/{code}')
    def annual_research(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                        period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            return annual_evidence(catalog, code, period)

    @app.post('/api/market/long-review/{code}')
    def long_research(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                      period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            return long_review(catalog, market, code, period)

    @app.post('/api/market/forensics/{code}')
    def forensic_checks(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                        period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            return forensic_review(catalog, code, period)

    @app.post('/api/market/operations/{code}')
    def operating_notices(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                          period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            return operations_review(catalog, market, code, period, include_timeline=True)

    @app.post('/api/market/capacity/{code}')
    def sector_capacity(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                        period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            key = (code, int(period[:4]), market_facts.KINDS[int(period[-1]) - 1])
            filing = market_facts.matched_filing(catalog, key, None)
            if not filing or filing['code'] != code:
                raise HTTPException(404, '本期未匹配公开三表，请重新打开公司。')
            result = capacity_trend(period, filing['industry'], filing['date'])
            return dict(result, code=code, requested=period, document=filing['document_id'])

    @app.post('/api/market/products/{code}')
    def company_products(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                         period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            return product_review(catalog, code, period)

    @app.post('/api/market/closing-value/{code}')
    def market_closing_value(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                             period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$'),
                             basis: Literal['disclosure', 'recent'] = 'disclosure'):
        with public_research():
            key = (code, int(period[:4]), market_facts.KINDS[int(period[-1]) - 1])
            filing = market_facts.matched_filing(catalog, key, None)
            if not filing or filing['code'] != code:
                raise HTTPException(404, '本期未匹配公开三表或证券代码已变动，请手动输入假设市值。')
            cutoff = quote_day(datetime.now(market_timezone))
            if basis == 'disclosure':
                cutoff = min(cutoff, date.fromisoformat(filing['date']))
            try:
                quote = closing_value(code, cutoff)
            except MarketUnavailable:
                quote = None
            if not quote:
                raise HTTPException(503, '未取得截止日往前 10 天内可核对的收盘总市值，已保留原输入。')
            return dict(quote, code=code, period=period, basis=basis, cutoff=cutoff.isoformat(),
                        document=filing['document_id'], disclosure=filing['date'])

    @app.get('/api/market/follow-up/{code}')
    def follow_up_market(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                         period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        return market_screen.follow_up(catalog, code, period)

    @app.get("/api/market/catalog")
    def market_catalog(q: str = Query(default="", max_length=40), year: str = Query(default="", pattern=r"^(?:20[0-9]{2})?$"),
                       board: Literal["sh", "sz", "bj", ""] = "", page: int = Query(default=1, ge=1, le=5000),
                       kind: Literal["all", "annual", "quarter", "q1", "h1", "q3"] = "annual", store: Store = workspace):
        result = catalog.list(q.strip(), int(year) if year else None, board, page, 24, kind=kind)
        result['kind'] = kind
        imported = store.imported_disclosures([row["id"] for row in result["rows"]])
        for row in result["rows"]:
            row["report_id"] = imported.get(row["id"])
        return result

    @app.post("/api/market/{code}/sync")
    def market_sync(code: str = PathParam(pattern=r"^[0-9]{6}$")):
        if guest_workspaces:
            raise HTTPException(403, "访客工作台仅支持查看已有目录。")
        stock = market_company(code)
        today = datetime.now(market_timezone).date()
        categories = ''.join(f'category_{category}_szsh;' for category in KINDS.values())
        rows, complete = market.query(stock, f'{today.year - 1}-01-01', today.isoformat(), category=categories)
        if not complete:
            raise MarketUnavailable("公告查询不完整，保留原目录，请稍后重试。")
        verified = [row for row in rows if disclosure_row(row) and belongs(row, stock)]
        for kind in KINDS:
            catalog.save(None, verified, {stock['orgId']: stock}, kind=kind)
        return {"code": code, "complete": True}

    @app.post('/api/market/follow-up/{code}')
    def online_follow_up(code: str = PathParam(pattern=r'^[0-9]{6}$'),
                         period: str = Query(pattern=r'^20[0-9]{2}Q[1-4]$')):
        with public_research():
            market_sync(code)
            return market_screen.follow_up(catalog, code, period, online=True)

    @app.post("/api/market/interim")
    def market_import_interim(body: AnnualImport, store: Store = workspace):
        if not import_lock.acquire(blocking=False):
            raise HTTPException(429, "有一份官方财报正在导入，请稍后再试。")
        try:
            row = catalog.record(body.id)
            if not row:
                raise HTTPException(404, "目录中没有这份财报或已有新版，请重新查询。")
            if prior := store.imported_disclosures([row["id"]]).get(row["id"]):
                return {"id": prior, "created": False}
            data = download_annual(row)
            labels = {"q1": "第一季度报告", "h1": "半年度报告", "q3": "第三季度报告"}
            report = parse_upload(data, f'{row["name"]}_{row["code"]}_{row["year"]}年{labels[row["kind"]]}.pdf')
            item = report.get("interim") or {}
            q = {"q1": 1, "h1": 2, "q3": 3}[row["kind"]]
            if (item.get("code") not in (row["code"], row["disclosed_code"]) or item.get("year") != row["year"] or
                    item.get("quarter") != q or item.get("half_year") != (q == 2)):
                raise HTTPException(422, "未能从 PDF 原文确认证券代码或报告期，请先查看官方原件。")
            report.update(disclosure={k: row[k] for k in ("id", "kind", "code", "name", "year", "title", "date", "url")},
                          company=row["name"], year=str(row["year"]))
            store.save(report, data, "application/pdf")
            return {"id": report["id"], "created": True}
        finally:
            import_lock.release()

    @app.get("/api/market/{code}/annual")
    def market_annual(code: str = PathParam(pattern=r"^[0-9]{6}$"), store: Store = workspace):
        stock = market_company(code)
        rows, complete = market.annual(stock)
        imported = store.imported_disclosures([row["id"] for row in rows])
        return {"code": code, "name": stock["name"], "years": YEARS, "complete": complete,
                "reports": [row | {"report_id": imported.get(row["id"])} for row in rows]}

    @app.get("/api/market/{code}/risk")
    def market_risk(code: str = PathParam(pattern=r"^[0-9]{6}$")):
        return market.risk(market_company(code))

    @app.post("/api/market/{code}/annual/{year}")
    def market_import(body: AnnualImport, year: int, code: str = PathParam(pattern=r"^[0-9]{6}$"), store: Store = workspace):
        if year not in YEARS:
            raise HTTPException(422, f"暂支持 {min(YEARS)}–{max(YEARS)} 年年报。")
        if not import_lock.acquire(blocking=False):
            raise HTTPException(429, "有一份官方年报正在导入，请稍后再试。")
        try:
            stock = market_company(code)
            rows, complete = market.annual(stock, refresh=True)
            if not complete:
                raise HTTPException(503, "公告查询不完整，暂不能确认年报版本，请稍后重试。")
            row = next((row for row in rows if row["year"] == year and row["id"] == body.id), None)
            if not row:
                raise HTTPException(409, "这份年报不在查询结果中或已有更新，请重新查询。")
            prior = store.imported_disclosures([row["id"]]).get(row["id"])
            if prior:
                return {"id": prior, "created": False}
            data = download_annual(row)
            report = parse_upload(data, f'{stock["name"]}_{code}_{year}年年度报告.pdf')
            extracted = ((report.get("profile") or {}).get("code") or {}).get("value")
            if extracted and extracted not in (code, row["disclosed_code"]):
                raise HTTPException(422, "PDF 识别出的证券代码与公告不一致，暂不导入，请查看原文。")
            report.update(disclosure=row, company=stock["name"], year=str(year))
            store.save(report, data, "application/pdf")
            return {"id": report["id"], "created": True}
        finally:
            import_lock.release()

    @app.get("/api/compare")
    def compare_reports(ids: str, store: Store = workspace):
        wanted = [i for i in dict.fromkeys(ids.split(",")) if i]
        if not 2 <= len(wanted) <= 4:
            raise HTTPException(422, "请选择 2 至 4 份报告进行对比。")
        records = [store.get(i) for i in wanted]
        if any(r.get("interim") for r in records):
            raise HTTPException(422, "季报请在单季研读页配对，不能与年报混用对比口径。")
        return compare(records)

    @app.post("/api/reports/demo")
    def demo(store: Store = workspace):
        # Loading the demo starts a fresh copy without modifying previous work.
        report = demo_report()
        report.update(id=uuid4().hex, created_at=now(), source_type="synthetic")
        return store.save(report)

    @app.post("/api/reports/diagnosis-demo")
    def business_demo(store: Store = workspace):
        report = diagnosis_demo()
        report.update(id=uuid4().hex, created_at=now())
        return store.save(run_automatic(report))

    @app.post("/api/reports/upload")
    async def upload(file: UploadFile = File(...), store: Store = workspace):
        name = file.filename or ""
        if Path(name).suffix.lower() not in (".pdf", ".txt"):
            raise HTTPException(415, "仅支持 PDF 和 UTF-8 TXT。")
        data = await file.read(LIMIT + 1)
        await file.close()
        if len(data) > LIMIT:
            raise HTTPException(413, "文件超过 12 MB，请压缩或拆分后上传。")
        report = await run_in_threadpool(parse_upload, data, name)
        return readout(store.save(report, data, "application/pdf" if name.lower().endswith(".pdf") else "text/plain; charset=utf-8"), store)

    @app.get("/api/reports/{rid}/changes")
    def report_changes(rid: str, store: Store = workspace):
        return change_ledger(store.get(rid), store.full())

    @app.post("/api/reports/{rid}/claim")
    def claim_check(rid: str, body: ClaimText, store: Store = workspace):
        report = store.get(rid)
        if report.get('interim'):
            return check_interim_claim(readout(report, store)['interim_view'], body.text)
        if not report.get("diagnosis"):
            raise HTTPException(409, "该报告还没有经营诊断，请先自动分析。")
        prior, _ = find_prior(report, store.full())
        result = check_claim(report, body.text, prior)
        return result

    def run_filing_question(report, text, store, *, research=False):
        text = text.strip()
        if len(text) < 2:
            raise HTTPException(422, '请输入完整的观点或问题。')
        if not question_configured:
            return {'status': 'not_configured', 'question': text, 'provider': question_provider, 'model_invoked': False,
                    'failure_reason': 'AgentArts 运行时地址或凭据未配置，本次没有发出模型请求。'}
        with question_lock:
            now_ = monotonic()
            while question_calls and now_ - question_calls[0] >= 3600:
                question_calls.popleft()
            if len(question_calls) >= 20 or not question_slots.acquire(blocking=False):
                return {'status': 'busy', 'question': text, 'provider': question_provider, 'model_invoked': False,
                        'failure_reason': '问答并发或频率限制已满，本次没有发出模型请求。'}
            question_calls.append(now_)
        try:
            kind = 'interim' if report.get('interim') else 'annual'
            model = agentarts.for_question(kind)
            def context(current, question):
                return question_research(current, question, market, local=not guest_workspaces)
            result = answer_report(readout(report, store), text, model, research=context if research else None)
            result.setdefault('provider', question_provider)
            result.setdefault('model_invoked', False)
            if model.model:
                agentarts.connected = True
                result.update(provider='agentarts', model=model.model)
                if getattr(model, 'question_id', None):
                    result['question_id'] = model.question_id
            return result
        except (HTTPError, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
            logging.getLogger(__name__).warning('Report question failed (%s)', type(error).__name__)
            provider = 'agentarts'
            response = getattr(error, 'response', None)
            status = response.status_code if isinstance(error, HTTPError) and response is not None else getattr(error, 'code', None)
            if status in (401, 403):
                reason = f'AgentArts 运行时鉴权或访问授权失败（HTTP {status}）。请检查调用身份和运行时访问权限。'
            elif status == 404:
                reason = 'AgentArts 运行时入口或访问版本不存在（HTTP 404）。请检查运行时地址与 Latest 版本。'
            elif status == 429:
                reason = 'AgentArts 运行时请求频率受限（HTTP 429），请稍后重试。'
            elif status is not None and status >= 500:
                reason = f'AgentArts 运行时或上游模型暂不可用（HTTP {status}）。请检查运行时日志与模型服务状态。'
            elif status is not None:
                reason = f'AgentArts 运行时返回 HTTP {status}，本次未得到可用回答。'
            elif isinstance(error, (HTTPError, urllib.error.URLError)):
                reason = 'AgentArts 运行时连接或响应超时，请检查网络、入口状态和响应时限。'
            elif isinstance(error, OSError):
                reason = '模型请求无法连接服务，请检查网络和 API 地址。'
            elif isinstance(error, (ValueError, TypeError, KeyError, AttributeError, IndexError)):
                reason = '回答处理或证据校验未通过；上游原始内容已隐藏。'
            else:
                reason = '问答处理异常，本次未返回回答；详细错误已隐藏。'
            return {'status': 'model_failed', 'question': text, 'provider': provider,
                    'model_invoked': bool(getattr(error, 'model_invoked', False)
                                          or getattr(locals().get('model'), 'invoked', False)
                                          ),
                    'failure_reason': reason}
        finally:
            question_slots.release()

    def start_filing_question(report, text, store, *, research=False):
        text = text.strip()
        if len(text) < 2:
            raise HTTPException(422, '请输入完整的观点或问题。')
        with question_jobs_lock:
            job, created = store.start_question_job(report['id'], text, research)
            if created:
                running_question_jobs.add(job['id'])
        if created:
            def work():
                store.update_question_job(job['id'], 'running')
                try:
                    result = run_filing_question(report, text, store, research=research)
                    store.update_question_job(job['id'], 'done', result)
                except Exception:
                    logging.getLogger(__name__).warning('Background report question failed')
                    store.update_question_job(job['id'], 'done', {
                        'status': 'model_failed', 'question': text, 'provider': 'agentarts',
                        'model_invoked': False, 'failure_reason': '观点验真后台任务异常，本次未生成回答。'})
                finally:
                    with question_jobs_lock:
                        running_question_jobs.discard(job['id'])
            Thread(target=work, name=f'claim-check-{job["id"][:8]}', daemon=True).start()
        return job

    @app.get('/api/reports/{rid}/question')
    def latest_filing_question(rid: str, store: Store = workspace):
        store.get(rid)
        job = store.latest_question_job(rid)
        if job['status'] in ('queued', 'running'):
            with question_jobs_lock:
                active = job['id'] in running_question_jobs
            if not active:
                result = {'status': 'model_failed', 'question': job['question'], 'provider': 'agentarts',
                          'model_invoked': False, 'failure_reason': '火眼服务在任务完成前重启，未能恢复本次调用。请重新提交观点。'}
                store.update_question_job(job['id'], 'done', result)
                job = store.get_question_job(rid, job['id'])
        return job

    @app.get('/api/reports/{rid}/question/jobs/{jid}')
    def filing_question_status(rid: str, jid: str, store: Store = workspace):
        store.get(rid)
        job = store.get_question_job(rid, jid)
        if job['status'] in ('queued', 'running'):
            with question_jobs_lock:
                active = job['id'] in running_question_jobs
            if not active:
                result = {'status': 'model_failed', 'question': job['question'], 'provider': 'agentarts',
                          'model_invoked': False, 'failure_reason': '火眼服务在任务完成前重启，未能恢复本次调用。请重新提交观点。'}
                store.update_question_job(job['id'], 'done', result)
                job = store.get_question_job(rid, job['id'])
        return job

    @app.post('/api/reports/{rid}/question')
    def report_question(rid: str, body: FilingQuestion, store: Store = workspace,
                        background: bool = Header(default=False, alias='X-Huoyan-Background')):
        report = store.get(rid)
        if background:
            return start_filing_question(report, body.text, store, research=body.research)
        return run_filing_question(report, body.text, store, research=body.research)

    @app.post('/api/reports/{rid}/passages')
    def report_passages(rid: str, body: PassageQuery, store: Store = workspace):
        report = store.get(rid)
        rows = retrieve_question(report, body.text)
        by_page = {}
        for row in rows:
            by_page.setdefault(row['page'], row)
        trained = bool(topics_for(body.text) and current_weights())
        return {'sources': list(by_page.values())[:5], 'ranking': 'trained' if trained else 'rules'}

    @app.get('/api/reports/{rid}/review')
    def report_local_review(rid: str, store: Store = workspace):
        return local_review(store.get(rid))

    @app.post('/api/reports/{rid}/review')
    def report_model_review(rid: str, body: ReviewRequest, store: Store = workspace):
        report = store.get(rid)
        try:
            return reviews.run(report, llm)
        except ReviewLimit as error:
            raise HTTPException(429, str(error)) from None

    @app.get('/api/reports/{rid}/analysis')
    def report_analysis(rid: str, store: Store = workspace):
        report = store.get(rid)
        analysis = analysis_for(report, annual_case(report, store))
        if analysis and analysis.get('mode') == 'model':
            analysis['can_refresh'] = refresh_available(report, analysis)
        job = analysts.job(rid)
        if job['status'] == 'done' and (not analysis or analysis.get('mode') != 'model'):
            # The worker can commit between the report read and the job lookup.
            report = store.get(rid)
            analysis = analysis_for(report, annual_case(report, store))
            if analysis and analysis.get('mode') == 'model':
                analysis['can_refresh'] = refresh_available(report, analysis)
            else:
                job = {'status': 'idle'}
        return {'analysis': analysis, 'job': job, 'model_configured': analysis_configured}

    @app.post('/api/reports/{rid}/analysis')
    def run_analysis(rid: str, body: ReviewRequest, store: Store = workspace):
        report = store.get(rid)
        if not report.get('diagnosis'):
            raise HTTPException(409, "该报告还没有经营诊断，请先自动分析。")
        checked_case = annual_case(report, store)
        current = analysis_for(report, checked_case)
        candidate, companion = supplemental_pair(report)
        if not analysis_configured or (current.get('mode') == 'model' and current.get('agentarts_runtime', '') == agentarts.cache_id
                                       and not refresh_available(report, current)):
            if not analysis_configured and current.get('mode') != 'model':
                current['model_note'] = '模型未配置，已使用本地分析引擎，未调用模型。'
            return {'analysis': current, 'job': {'status': 'idle'}, 'model_configured': analysis_configured}
        try:
            # Runs in the background so a slow model never holds the request open past proxy timeouts.
            def engine(current_report, model, verification, *, market_context):
                return analysts.run(current_report, model, verification, market_context=market_context, checked_case=checked_case)

            analysts.start(rid, report, analysis_model, lambda result, key: save_reading(store, rid, result, key),
                           runner=lambda r, _: run_reading(engine, r, 'annual',
                                                           lambda: verification_for(rid, r, candidate, companion, store),
                                                           (candidate, companion)))
        except AnalystLimit as error:
            raise HTTPException(429, str(error)) from None
        return {'analysis': current, 'job': analysts.job(rid), 'model_configured': True}

    @app.get('/api/reports/{rid}/interim-analysis')
    def interim_analysis(rid: str, store: Store = workspace):
        report = readout(store.get(rid), store)
        if not report.get('interim_view'):
            raise HTTPException(409, '此入口仅适用于季报和半年报。')
        status = report['interim_view']['ai']
        if status['job']['status'] == 'done' and not status['result']:
            # A worker may have saved between our SQLite read and the job lookup.
            status = readout(store.get(rid), store)['interim_view']['ai']
            if not status['result'] and status['job']['status'] == 'done':
                status['job'] = {'status': 'idle'}  # a previously cached result is stale for this fact pack
        return status

    @app.post('/api/reports/{rid}/interim-analysis')
    def start_interim_analysis(rid: str, body: ReviewRequest, store: Store = workspace):
        report = readout(store.get(rid), store)
        view = report.get('interim_view')
        if not view or not view['reading']:
            raise HTTPException(409, '没有可供深度分析的已提取数据。')
        status = view['ai']
        if (status['result'] and not status['can_refresh']) or not analysis_configured:
            return status
        candidate, companion = supplemental_pair(report)
        key = 'interim:' + rid
        try:
            def engine(r, model, verification, *, market_context):
                return run_interim_model(r, model, analysts.timeout, verification, market_context=market_context)

            analysts.start(key, report, analysis_model,
                           lambda result, cache: save_reading(store, rid, result, cache, interim=True),
                           runner=lambda r, _: run_reading(engine, r, 'interim',
                                                           lambda: verification_for(key, r, candidate, companion, store),
                                                           (candidate, companion)))
        except AnalystLimit as error:
            raise HTTPException(429, str(error)) from None
        return {'result': None, 'job': {'status': 'running'}, 'model_configured': True}

    @app.get("/api/reports/{rid}")
    def get_report(rid: str, store: Store = workspace):
        return readout(store.get(rid), store)

    @app.post('/api/reports/{rid}/sample-comparison')
    def compare_samples(rid: str, selection: SampleRequest, store: Store = workspace):
        report = store.get(rid)
        others = [store.get(other) for other in selection.ids]
        result = industry_chain.local_comparison(report, others)
        if not result:
            raise HTTPException(409, '请选择不同公司、同年同报告期且两期收入可核对的报告。')
        return result

    @app.post('/api/reports/{rid}/industry-chain')
    def industry_check(rid: str, store: Store = workspace):
        if guest_workspaces:
            raise HTTPException(403, '访客工作台不能发起产业链核查。')
        report = store.get(rid)
        if not chain_slot.acquire(blocking=False):
            raise HTTPException(429, '另一个产业链核查正在进行。')
        try:
            def load(row, pattern):
                try:
                    parsed = parse_upload(download_annual(row), 'official-filing.pdf')
                    return industry_chain.public_snapshot(parsed, row, pattern)
                except (HTTPException, MarketUnavailable, ValueError, OSError):
                    return None

            result = industry_chain.build(report, catalog, load)
            if not result:
                raise HTTPException(409, '当前报告不支持产业链核查。')
            return result
        finally:
            chain_slot.release()

    @app.get('/api/reports/{rid}/trend-bases')
    def report_trend_bases(rid: str, store: Store = workspace):
        report = store.get(rid)
        if not report.get('interim'):
            return {'status': 'not_available'}
        view = readout(report, store, fetch_prior=True)['interim_view']
        return view.get('trend_bases', {'status': 'not_available'})

    @app.get('/api/reports/{rid}/listing-rules')
    def report_listing_rules(rid: str, store: Store = workspace):
        report = store.get(rid)
        code, _, _ = identity(report)
        if not re.fullmatch(r'\d{6}', code):
            return {'status': 'unsupported', 'notice': '报告未识别出可核实的证券代码，不能匹配上市规则。'}
        if not re.fullmatch(r'00\d{4}', code):
            return {'status': 'unsupported', 'notice': '本模块暂支持深交所主板 2026 年规则；不会套用到其他板块。'}
        try:
            stock = market.company(code)
        except MarketUnavailable:
            return {'status': 'unavailable', 'notice': '证券目录暂不可用，尚不能核实所属市场。'}
        if not stock:
            return {'status': 'unsupported', 'notice': '公开证券目录未匹配到该证券；不据此推断上市状态。'}
        return listing_screen.assess(stock, report)

    @app.get('/api/reports/{rid}/company-brief')
    def official_company_brief(rid: str, store: Store = workspace):
        report = store.get(rid)
        code, year, kind = identity(report)
        if not re.fullmatch(r'[0-9]{6}', code):
            return {'fields': {}, 'status': 'not_available'}
        rows = catalog.company_filings(code, year - 2) if year and kind in FILING_ORDER else []
        if len({r['issuer'] for r in rows}) > 1:
            return {'fields': {}, 'status': 'not_available'}
        candidates = sorted((r for r in rows if r['kind'] in ('annual', 'h1') and
                             (r['year'], FILING_ORDER[r['kind']]) <= (year, FILING_ORDER[kind])),
                            key=lambda r: (r['year'], FILING_ORDER[r['kind']], r['date']), reverse=True)
        result, failed = {}, False
        present_fields = set((report.get('profile') or {}).get('company_brief', {}))
        for row in candidates[:2]:
            key = (row['id'], row['code'], row['issuer'])
            with company_brief_lock:
                fields = company_brief_cache.get(key)
            if fields is None:
                if not company_brief_slots.acquire(blocking=False):
                    failed = True
                    break
                try:
                    parsed = parse_upload(download_annual(row), 'official-filing.pdf')
                    reported_code, reported_year, reported_kind = identity(parsed)
                    if (reported_code not in (row['code'], row['disclosed_code']) or reported_year != row['year'] or reported_kind != row['kind']):
                        failed = True
                        continue
                    fields = {k: {name: field[name] for name in ('value', 'page')} |
                              {'url': row['url'], 'period': filing_ref(row)['label']}
                              for k, field in parsed['profile']['company_brief'].items()}
                    with company_brief_lock:
                        if len(company_brief_cache) >= 128:
                            company_brief_cache.pop(next(iter(company_brief_cache)))
                        company_brief_cache[key] = fields
                except (MarketUnavailable, HTTPException):
                    failed = True
                    continue
                finally:
                    company_brief_slots.release()
            for k, field in fields.items():
                result.setdefault(k, field)
            if result:
                break
        if len(present_fields | result.keys()) < 3:
            with company_brief_lock:
                cached = public_brief_cache.get(code)
            public = cached[1] if cached and monotonic() - cached[0] < 3600 else None
            if public is None:
                try:
                    public = lookup_public_profile(code)
                    with company_brief_lock:
                        if len(public_brief_cache) >= 128:
                            public_brief_cache.pop(next(iter(public_brief_cache)))
                        public_brief_cache[code] = monotonic(), public
                except MarketUnavailable:
                    public, failed = {}, True
            for key, field in public.items():
                if key not in present_fields:
                    result.setdefault(key, field)
        return {'fields': result, 'status': 'checked' if result else 'unavailable' if failed else 'not_available'}

    @app.delete("/api/reports/{rid}", status_code=204)
    def delete_report(rid: str, store: Store = workspace):
        store.delete(rid)
        return Response(status_code=204)

    @app.put("/api/reports/{rid}/inputs")
    def update_inputs(rid: str, inputs: Inputs, store: Store = workspace):
        report = store.get(rid)
        metrics = [item.model_dump(exclude_none=True) for item in inputs.metrics]
        claims = [item.model_dump(exclude_none=True) for item in inputs.claims]
        for items in (metrics, claims):
            if len({item["id"] for item in items}) != len(items):
                raise HTTPException(422, "指标和陈述的 ID 必须各自唯一。")
        evidence = {e["id"] for e in report["evidence"]}
        metric_ids = {m["id"] for m in metrics}
        if any(item["evidence_id"] not in evidence for item in metrics + claims) or any(item.get("previous_evidence_id") and item["previous_evidence_id"] not in evidence for item in metrics):
            raise HTTPException(422, "请选择文档中真实存在的原文证据。")
        if any(item["metric_id"] not in metric_ids for item in claims):
            raise HTTPException(422, "陈述必须关联一个存在的指标。")
        report.update(metrics=metrics, claims=claims, findings=[], status="ready")
        report.pop("analyzed_at", None)
        report.pop("legacy_notice", None)
        return store.save(report)

    @app.post("/api/reports/{rid}/analyze")
    def analyze(rid: str, store: Store = workspace):
        report = store.get(rid)
        if not report["claims"]:
            return store.save(run_automatic(report, refresh_profile=False))
        report.update(findings=analyze_report(report), status="analyzed", analyzed_at=now())
        return store.save(report)

    @app.post("/api/reports/{rid}/automatic")
    def automatic(rid: str, store: Store = workspace):
        return readout(store.save(run_automatic(store.get(rid), refresh_profile=False)), store)

    @app.get("/api/reports/{rid}/source")
    def source(rid: str, store: Store = workspace):
        row = store.source(rid)
        if not row[0]:
            raise HTTPException(404, "合成样例没有真实 PDF，证据面板展示的是合成片段。")
        return Response(row[0], media_type=row[1], headers={"Content-Disposition": 'inline; filename="source.pdf"' if row[1] == "application/pdf" else 'inline; filename="source.txt"'})

    @app.get("/api/reports/{rid}/evidence/{eid}")
    def evidence_source(rid: str, eid: str, store: Store = workspace):
        report = store.get(rid)
        item = next((e for e in report["evidence"] if e["id"] == eid), None)
        if not item:
            raise HTTPException(404, "原文位置不存在。")
        return {k: report.get(k) for k in ("id", "name", "source_type", "pages", "synthetic")} | {"evidence": [item]}

    @app.get("/api/reports/{rid}/pages/{index}.png")
    def page_preview(rid: str, index: int = PathParam(ge=1, le=500), store: Store = workspace):
        report = store.get(rid)
        if report.get("source_type") != "pdf":
            raise HTTPException(415, "此资料没有可预览的 PDF 原件。")
        row = store.source(rid)
        if not row[0] or row[1] != "application/pdf":
            raise HTTPException(404, "原始 PDF 不存在。")
        return Response(render_page(row[0], index), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/reports/{rid}/pages/{index}/tables")
    def page_tables(rid: str, index: int = PathParam(ge=1, le=500), store: Store = workspace):
        row = store.source(rid)
        if not row[0] or row[1] != 'application/pdf':
            raise HTTPException(415, '此资料没有可识别的 PDF 原件。')
        if not table_slots.acquire(blocking=False):
            raise HTTPException(503, '表格识别繁忙，请稍后重试。')
        try:
            return JSONResponse(extract_page_tables(row[0], index), headers={'Cache-Control': 'private, no-store'})
        finally:
            table_slots.release()

    @app.get("/api/reports/{rid}/export")
    def export(rid: str, format: Literal["md", "json", "csv"] = "md", store: Store = workspace):
        report = store.get(rid)
        if report.get("interim") and format != "json":
            raise HTTPException(422, "季报研读目前支持 JSON 导出。")
        if report.get("interim"):
            report = readout(report, store)
        if format == 'md':
            body = export_markdown(report, annual_case(report, store))
        else:
            body = export_csv(report) if format == 'csv' else json.dumps(report, ensure_ascii=False, indent=2)
        return Response(body, media_type={"md": "text/markdown; charset=utf-8", "csv": "text/csv; charset=utf-8", "json": "application/json"}[format],
                        headers={"Content-Disposition": f'attachment; filename="huoyan-report.{format}"'})

    static = Path(web_root) if web_root is not None else ROOT / "web"
    if static.exists():
        app.mount("/static", StaticFiles(directory=static), name="static")

        @app.get("/", include_in_schema=False)
        def home():
            return FileResponse(static / "index.html", headers={"Cache-Control": "no-cache"})

        @app.get("/{path:path}", include_in_schema=False)
        def frontend(path: str):
            if path == "api" or path.startswith(("api/", "static/")) or "." in path.split("/")[-1]:
                raise HTTPException(status_code=404, detail="资源不存在")
            return home()

    return app


if preview_dir := os.environ.get('HUOYAN_LOCAL_PREVIEW_DIR'):
    preview = Path(preview_dir)
    app = create_app(preview / 'reports.db', catalog_path=preview / 'catalog.db', web_root=preview / 'web')
else:
    app = create_app()
