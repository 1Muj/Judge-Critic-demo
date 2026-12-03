"""Tool-driven Critic: read the evidence it needs instead of receiving all of it.

The fixed Critic path hands one request the whole evidence pack — every runtime
state, the full HTML, twelve screenshots and the designer experience bundle — and
asks for the complete review JSON back in one response. Measured on a delivery
page that is ~68k characters plus ~900KB of image data going in, and up to 10k
tokens of JSON coming out. One unrecoverable consequence: a large page can take
longer to answer than any sane timeout, so the review never lands.

This module inverts that. The Critic starts with a compact index and a set of
tools:

    look <id>      attach that state's screenshot (pixels enter once)
    read <id>      read a state's page text and controls, or the requirement
    code <q>       search the submitted HTML for a fragment
    skill <ids>    read designer experience records in full
    record {...}   write down one finding as soon as it is established
    finish {...}   submit the ten scores and close the review

Two properties matter. Findings accumulate one at a time, so the final response
only carries the scores rather than every field of every issue. And each piece of
evidence is fetched only if the model decides it needs it, so the per-request
input stays small regardless of how large the page is.

The output still satisfies the existing `critic-review/1.0` contract, including
the evidence-reference checks in `review_contract.validate_generated_review`.
Nothing here scores on the model's behalf, and a dimension may only be given a
score if the model actually read something supporting it.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from review_contract import (
    DIMS, SCHEMA, SCORE_TEXT, SEVERITY_TEXT, TAXONOMY,
    validate_generated_review,
)

MAX_TURNS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_TURNS', '14'))
MAX_CALLS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_CALLS', '40'))
TURN_SECONDS = float(os.getenv('UI_JUDGE_CRITIC_HARNESS_TURN_SECONDS', '420'))
STATE_TEXT_CHARS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_STATE_CHARS', '1200'))
CODE_SNIPPET_CHARS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_CODE_CHARS', '900'))
CODE_TOTAL_CHARS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_CODE_TOTAL', '4000'))
LOOK_MAX_SIDE = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_LOOK_SIDE', '1440'))
TRANSCRIPT_TURNS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_TRANSCRIPT', '6'))
# Recent turns keep full tool results; older ones in the window keep only what was
# called and a short head of each result. Content that has scrolled out of the full
# window can always be fetched again with read/code, so nothing becomes unreachable.
# Default keeps every turn in the window in full. Compacting older turns (e.g. 2) cut
# input 30-50% but made issue counts swing 5-9 across reruns with no speed gain.
FULL_TURNS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_FULL_TURNS', str(TRANSCRIPT_TURNS)))
OLD_RESULT_CHARS = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_OLD_RESULT_CHARS', '240'))


def _compact_turn(entry):
    calls = []
    for c in entry.get('calls') or []:
        result = c.get('result')
        text = json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result
        if len(text) > OLD_RESULT_CHARS:
            text = text[:OLD_RESULT_CHARS] + f'…（已省略{len(text) - OLD_RESULT_CHARS}字；需要时重新 read/code）'
        calls.append({'tool': c.get('tool'), 'args': c.get('args'), 'result': text})
    return {'turn': entry.get('turn'), 'thought': entry.get('thought'), 'calls': calls}
TURN_RETRIES = int(os.getenv('UI_JUDGE_CRITIC_HARNESS_TURN_RETRIES', '2'))


def _fatal(exc):
    """Errors that another attempt cannot fix: billing, credentials, missing config.

    A deadline abort is never fatal: a hung connection is exactly what a retry fixes.
    """
    text = str(exc)
    if '主动中止' in text:
        return False
    return any(k in text for k in ('欠费', '账户余额不足', 'Arrearage', 'HTTP 401', 'HTTP 403', '密钥'))


class ToolCall(BaseModel):
    """One tool invocation. Flat arguments are folded into args.

    Models routinely emit {"tool":"look","id":"runtime-3"} rather than nesting
    under "args". Rejecting that shape aborted whole turns in the Judge harness
    before this was absorbed, so the same tolerance applies here.
    """

    model_config = ConfigDict(extra='allow')
    tool: str = Field(min_length=1, max_length=40)
    args: dict = Field(default_factory=dict)

    @model_validator(mode='after')
    def fold_flat_arguments(self):
        extras = getattr(self, '__pydantic_extra__', None) or {}
        merged = {k: v for k, v in extras.items() if v is not None}
        if merged:
            self.args = {**merged, **dict(self.args or {})}
        return self


class CriticTurn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    thought: str = ''
    calls: list[ToolCall] = Field(min_length=1, max_length=6)

    @field_validator('calls', mode='before')
    @classmethod
    def trim_excess_calls(cls, calls):
        # M12-2 实测：模型偶尔一轮给出 7 个以上调用，整轮被拒绝，重试又得到同样长度，
        # 最终走兜底。多出的调用丢弃即可；若 finish 在被丢弃的部分，保留它并放到最后。
        if isinstance(calls, list) and len(calls) > 6:
            def name(c):
                return c.get('tool') if isinstance(c, dict) else getattr(c, 'tool', None)
            finish = next((c for c in calls if name(c) == 'finish'), None)
            kept = [c for c in calls if name(c) != 'finish'][:5 if finish is not None else 6]
            calls = kept + ([finish] if finish is not None else [])
        return calls

    @field_validator('calls')
    @classmethod
    def finish_is_last(cls, calls):
        for index, call in enumerate(calls):
            if call.tool == 'finish' and index != len(calls) - 1:
                raise ValueError('finish 必须是本轮的最后一个调用')
        return calls


class Region(BaseModel):
    model_config = ConfigDict(extra='forbid')
    evidenceId: str
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    imageWidth: float = Field(gt=0)
    imageHeight: float = Field(gt=0)
    label: str = ''

    @model_validator(mode='after')
    def inside_image(self):
        if self.x + self.width > self.imageWidth + 1 or self.y + self.height > self.imageHeight + 1:
            raise ValueError('框选范围超出截图')
        return self


class Finding(BaseModel):
    """One concrete issue, recorded the moment it is established."""

    model_config = ConfigDict(extra='forbid')
    dimensionId: str
    title: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    impact: str = Field(min_length=1)
    fix: str = Field(min_length=1)
    impactSeverity: str
    severityRationale: str = Field(min_length=1)
    score: int | None = None
    scoreRationale: str = Field(min_length=1)
    evidenceIds: list[str] = Field(min_length=1)
    region: Region | None = None
    regionReason: str = ''
    selector: str = ''

    @field_validator('dimensionId')
    @classmethod
    def known_dimension(cls, value):
        if value not in DIMS:
            raise ValueError('dimensionId 必须是 S1–S5、D1–D5 之一')
        return value

    @field_validator('impactSeverity')
    @classmethod
    def known_severity(cls, value):
        if value not in SEVERITY_TEXT:
            raise ValueError('impactSeverity 只能是轻微／中等／严重')
        return value

    @field_validator('score')
    @classmethod
    def whole_score(cls, value):
        if value is not None and value not in SCORE_TEXT:
            raise ValueError('score 只能是 1–5 或 null')
        return value

    @model_validator(mode='after')
    def region_or_reason(self):
        if self.region is None and not self.regionReason.strip():
            raise ValueError('region 为 null 时须用 regionReason 说明无法定位的原因')
        if self.region is not None and self.region.evidenceId not in self.evidenceIds:
            raise ValueError('region.evidenceId 必须出现在本条的 evidenceIds 中')
        return self


class DimensionScore(BaseModel):
    model_config = ConfigDict(extra='forbid')
    dimensionId: str
    score: int
    rationale: str = Field(min_length=1)
    highlight: str = ''
    evidenceIds: list[str] = Field(default_factory=list)
    assessmentBasis: str = ''
    assumptions: list[str] = Field(default_factory=list)

    @field_validator('dimensionId')
    @classmethod
    def known_dimension(cls, value):
        if value not in DIMS:
            raise ValueError('dimensionId 必须是 S1–S5、D1–D5 之一')
        return value

    @field_validator('score')
    @classmethod
    def whole_score(cls, value):
        if value not in SCORE_TEXT:
            raise ValueError('score 必须是 1–5 的整数，不允许 null')
        return value


class FinalReport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scores: list[DimensionScore]
    summary: str = ''
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def exactly_ten(self):
        ids = [s.dimensionId for s in self.scores]
        if len(ids) != 10 or set(ids) != set(DIMS):
            missing = sorted(set(DIMS) - set(ids))
            extra = sorted(set(ids) - set(DIMS))
            detail = []
            if missing:
                detail.append('缺少 ' + '、'.join(missing))
            if extra:
                detail.append('多出 ' + '、'.join(extra))
            if len(ids) != len(set(ids)):
                detail.append('有重复维度')
            raise ValueError('scores 必须恰好包含 S1–S5、D1–D5 各一次（' + '；'.join(detail) + '）')
        return self


TOOL_MANUAL = """【可用工具】每次响应输出一个 JSON 对象：
{"thought":"本轮打算确认什么","calls":[{"tool":"工具名","args":{...}}]}
一轮可以包含多个调用，按顺序执行，最多 6 个；"finish" 必须是最后一个。不要输出别的内容。

- index {}  重新列出全部证据的索引（运行态、布局图、需求、HTML 篇幅）。
- look {"id":"runtime-3"}  查看该状态的截图。同一张图只会传一次，重复调用返回提示。
- read {"id":"runtime-3"}  读取该状态的页面文字与可见控件；id 为 requirement 时返回原始需求。
- read {"id":"html","full":true}  返回 HTML 源码摘要（默认返回开头部分，建议改用 code 精确检索）。
- code {"query":"addEventListener","limit":6}  在提交的 HTML 中按关键词检索，返回带行号的片段。
- skill {"ids":["E073","E075"]}  读取设计师经验的完整内容与成立条件。
- record {...}  记录一条具体问题，字段见下。
- finish {...}  提交十维分数并结束。必须在所有维度都判断完成后调用。

【record 字段】以下是必填：
  dimensionId    S1–S5、D1–D5
  title          一句话说清问题
  evidence       具体观察：在哪、看到什么、引用了哪些证据 id
  impact         对用户完成任务的影响
  fix            具体改善建议
  impactSeverity 轻微／中等／严重
  severityRationale  为什么是这个程度
  score          该条问题自身的 1–5 分或 null
  scoreRationale 该条分数的理由
  evidenceIds    本条引用的证据 id 数组，必须真实存在
  region         给 {evidenceId,x,y,width,height,imageWidth,imageHeight,label}，
                 坐标为原图像素、左上角原点，imageWidth/Height 用 look 返回的尺寸。
                 只要这条问题对应的证据里有一张你**确实用 look 看过**的截图，就必须给出 region；
                 只有该问题本身无法用任何单张截图表达（如跨页面状态不一致）时才传 null，
                 并在 regionReason 说明为什么单张截图表达不了——不要拿「文字证据已足够」
                 当作不给框的理由。

【finish 字段】
  scores       S1–S5、D1–D5 各一条：{dimensionId, score, rationale, highlight, evidenceIds,
               assessmentBasis, assumptions}
  summary      一段总评
  limitations  本次评审的限制或未覆盖项

【判断规则】
1. 给分必须基于自己看过的证据。没有读过任何支撑材料就打分会被拒绝。
2. score 为 1、2、3 的维度，必须先用 record 记录至少一条同维度的问题，否则 finish 会被拒绝。
3. 5 分必须在 highlight 写出可核对的设计亮点；4 分表示没有问题、满足要求。
4. 十个维度每项都必须给出 1–5 的整数分，不允许 null。证据偏弱时按现有证据做最佳判断，并在 rationale 写明缺什么、依据有限。
5. S3/S5 应有实际看过的截图；S4 应有桌面与手机两种尺寸；D2/D3/D4 应有操作后的状态；
   D5 没有带时间信息的连续帧时，依据静态截图、CSS 过渡与代码中的状态切换方式给分，并在 rationale 写明没有连续帧、依据有限。
6. 有原始需求时 S1 的 evidenceIds 必须包含 requirement，并写 assessmentBasis="provided"；
   没有原始需求时若给分，写 assessmentBasis="inferred" 并在 assumptions 列出推断依据。
7. 代码可以说明实现方式与规则，但不能代替实际运行结果。代码与页面表现矛盾时以页面为准，
   并在 evidence 中说明分歧。
8. 工具报错说明参数有问题或证据不存在，换一种做法；不要把工具错误写成 UI 缺陷。
9. 每条问题独立评分与独立严重度，不要照抄所属维度的分数。
10. 框选是给人看的定位手段。看过截图却不给框，等于让人自己去画面里找；只有确实无法用
    单张截图表达的问题才留空。"""


class CriticHarness:
    """Run the Critic as a bounded tool loop over one evidence pack."""

    def __init__(self, ask, payload, evidence, judge_result, *, skill_bundle=None,
                 evidence_dir=None, max_turns=MAX_TURNS, max_calls=MAX_CALLS,
                 turn_seconds=TURN_SECONDS, clock=time.monotonic, progress=None):
        """ask(schema, instructions, content, stage) -> validated model object."""
        self.ask = ask
        self.progress = progress
        self.payload = payload or {}
        self.evidence = list(evidence or [])
        self.judge_result = judge_result or {}
        self.skill_bundle = skill_bundle or None
        self.evidence_dir = Path(evidence_dir) if evidence_dir else None

        self.max_turns = max(1, max_turns)
        self.max_calls = max(1, max_calls)
        self.turn_seconds = turn_seconds
        self.clock = clock

        self.by_id = {e['id']: e for e in self.evidence if e.get('id')}
        self.findings: list[Finding] = []
        self.touched: set[str] = set()
        self.looked: set[str] = set()
        self.sent_digests: set[str] = set()
        self.transcript: list[dict] = []
        # Image parts produced by this turn's look calls, attached to the NEXT
        # request as real image content. They must never be serialised into the
        # transcript: base64 in JSON text both bloats the request and defeats the
        # point of sending pixels once.
        self.pending_images: list[dict] = []
        self.calls_used = 0
        self.started = clock()
        self.report: FinalReport | None = None
        self.stop_reason: str | None = None

    # ------------------------------------------------------------ evidence

    def _image_bytes(self, item):
        """Return PNG bytes for an evidence item, or None when unavailable."""
        uri = item.get('dataUrl') or ''
        if uri.startswith('data:image'):
            import base64
            return base64.b64decode(uri.split(',', 1)[1])
        if self.evidence_dir is not None and item.get('imageFile'):
            path = (self.evidence_dir / item['imageFile']).resolve()
            if path.is_file() and str(path).startswith(str(self.evidence_dir.resolve())):
                return path.read_bytes()
        return None

    def _has_image(self, item):
        return bool(item.get('dataUrl')) or self._reads_from_disk(item)

    def _reads_from_disk(self, item):
        if self.evidence_dir is None or not item.get('imageFile'):
            return False
        path = (self.evidence_dir / item['imageFile']).resolve()
        return path.is_file() and str(path).startswith(str(self.evidence_dir.resolve()))

    def _index_rows(self):
        rows = []
        for item in self.evidence:
            kind = item.get('kind')
            if kind == 'runtime':
                try:
                    content = json.loads(item.get('content') or '{}')
                except ValueError:
                    content = {}
                state = content.get('state') or {}
                task = content.get('task') or {}
                action = content.get('incomingAction') or {}
                reason = (action.get('action') or {}).get('reason') or ''
                text = (state.get('text') or '').replace('\n', ' ').strip()
                rows.append({
                    'id': item.get('id'),
                    'type': 'state',
                    'task': (task.get('id') or '') + ' ' + (task.get('goal') or '')[:38],
                    'reachedBy': reason[:56] or '任务初始状态',
                    'text': text[:96],
                    'image': self._has_image(item),
                    'size': (f"{item.get('imageWidth')}x{item.get('imageHeight')}"
                             if item.get('imageWidth') else ''),
                })
            elif kind == 'screenshot':
                rows.append({'id': item.get('id'), 'type': 'layout-' + str(item.get('view')),
                             'image': self._has_image(item),
                             'size': (f"{item.get('imageWidth')}x{item.get('imageHeight')}"
                                      if item.get('imageWidth') else '')})
            elif kind == 'html':
                rows.append({'id': 'html', 'type': 'html-source',
                             'chars': len(item.get('content') or '')})
            elif kind == 'requirement':
                rows.append({'id': 'requirement', 'type': 'requirement',
                             'chars': len(item.get('content') or '')})
            elif kind == 'measurement':
                rows.append({'id': item.get('id'), 'type': 'dom-measurement',
                             'note': 'Playwright 桌面/手机实测属性组，用 read 读取'})
            else:
                rows.append({'id': item.get('id'), 'type': kind or 'other'})
        return rows

    def _task_summary(self):
        seen, tasks = set(), []
        for item in self.evidence:
            if item.get('kind') != 'runtime' or not item.get('content'):
                continue
            try:
                content = json.loads(item['content'])
            except ValueError:
                continue
            task = content.get('task') or {}
            key = task.get('id')
            if not key or key in seen:
                continue
            seen.add(key)
            verdict = (content.get('verification') or {}).get('status', '')
            tasks.append({'id': key, 'goal': (task.get('goal') or '')[:70], 'verdict': verdict})
        return tasks

    # --------------------------------------------------------------- tools

    def _tool_index(self, args):
        return {'evidence': self._index_rows(), 'tasks': self._task_summary()}

    def _tool_look(self, args):
        eid = str(args.get('id') or '')
        item = self.by_id.get(eid)
        if item is None:
            return {'error': f'没有名为 {eid} 的证据', 'hint': '可先调用 index 查看可用 id'}
        data = self._image_bytes(item)
        if data is None:
            return {'error': f'{eid} 没有可用截图；可用 read 读取它的页面文字',
                    'image': False}
        digest = hashlib.sha256(data).hexdigest()
        self.touched.add(eid)
        if digest in self.sent_digests:
            return {'id': eid, 'image': False,
                    'note': '这张截图与本次已展示过的某张完全相同，未重复传输',
                    'imageWidth': item.get('imageWidth'), 'imageHeight': item.get('imageHeight')}
        self.sent_digests.add(digest)
        self.looked.add(eid)
        return {'id': eid, 'image': True, 'data': data,
                'imageWidth': item.get('imageWidth'), 'imageHeight': item.get('imageHeight'),
                'note': '框选坐标请使用 imageWidth × imageHeight 的原始像素'}

    def _tool_read(self, args):
        eid = str(args.get('id') or '')
        item = self.by_id.get(eid)
        if item is None:
            return {'error': f'没有名为 {eid} 的证据'}
        kind = item.get('kind')
        self.touched.add(eid)
        if kind == 'requirement':
            return {'id': 'requirement', 'content': item.get('content') or ''}
        if kind == 'html':
            text = item.get('content') or ''
            if args.get('full'):
                return {'id': 'html', 'chars': len(text), 'content': text[:12000]}
            return {'id': 'html', 'chars': len(text),
                    'content': text[:2500],
                    'note': '这是开头部分；要确认具体实现请用 code 检索关键词'}
        if kind == 'screenshot':
            return {'id': eid, 'type': 'layout', 'note': '布局图请用 look 查看'}
        if kind == 'measurement':
            return {'id': eid, 'type': 'measurement', 'content': item.get('content') or ''}
        try:
            content = json.loads(item.get('content') or '{}')
        except ValueError:
            return {'error': '这条证据的内容无法解析'}
        state = content.get('state') or {}
        controls = state.get('controls') or []
        return {
            'id': eid,
            'url': state.get('url', ''),
            'title': state.get('title', ''),
            'text': (state.get('text') or '')[:STATE_TEXT_CHARS],
            'controls': controls[:24],
            'errors': [str(x)[:150] for x in (state.get('errors') or [])[-3:]],
            'task': content.get('task'),
            'verification': content.get('verification'),
        }

    def _tool_code(self, args):
        query = str(args.get('query') or '').strip()
        if not query:
            return {'error': 'query 不能为空；请给出函数名、class、选择器或文案片段'}
        item = self.by_id.get('html')
        if item is None:
            return {'error': '本次没有提供 HTML 源码'}
        source = item.get('content') or ''
        self.touched.add('html')
        limit = max(1, min(int(args.get('limit') or 6), 10))
        lowered, needle = source.lower(), query.lower()
        hits, start = [], 0
        while len(hits) < limit:
            found = lowered.find(needle, start)
            if found < 0:
                break
            hits.append(found)
            start = found + max(1, len(needle))
        if not hits:
            return {'query': query, 'matches': 0,
                    'note': '未找到；可换用更短的关键词或其他标识符'}
        snippets, spent = [], 0
        for found in hits:
            if spent >= CODE_TOTAL_CHARS:
                break
            line = source.count('\n', 0, found) + 1
            fragment = source[max(0, found - 240): found + len(query) + 640]
            fragment = fragment[: min(CODE_SNIPPET_CHARS, CODE_TOTAL_CHARS - spent)]
            spent += len(fragment)
            snippets.append({'line': line, 'snippet': fragment})
        return {'query': query, 'matches': len(hits), 'returned': len(snippets),
                'truncated': len(snippets) < len(hits), 'snippets': snippets}

    def _tool_skill(self, args):
        if not self.skill_bundle:
            return {'error': '本轮没有启用设计师经验包'}
        wanted = args.get('ids')
        records = self.skill_bundle.get('records') or []
        by_id = {r.get('id'): r for r in records}
        if not wanted:
            return {'available': list(by_id),
                    'note': '用 skill {"ids":[...]} 读取完整经验与成立条件'}
        out = []
        for key in (wanted if isinstance(wanted, list) else [wanted]):
            key = str(key)
            if key in by_id:
                out.append(by_id[key])
            else:
                out.append({'id': key, 'error': '本次候选里没有这条经验'})
        return {'records': out}

    def _tool_record(self, args):
        payload = dict(args or {})
        payload.setdefault('regionReason', '')
        finding = Finding.model_validate(payload)
        unknown = [e for e in finding.evidenceIds if e not in self.by_id and e != 'requirement']
        if unknown:
            return {'error': '引用了不存在的证据：' + '、'.join(unknown),
                    'available': sorted(self.by_id)[:12] + ['requirement']}
        self.findings.append(finding)
        return {'recorded': len(self.findings), 'id': f'issue-{len(self.findings)}',
                'dimensionId': finding.dimensionId, 'title': finding.title[:40],
                'next': '继续核对其他维度，全部判断完成后再 finish'}

    def _tool_finish(self, args):
        report = FinalReport.model_validate(args or {})
        # Every scored dimension must rest on evidence the model actually read.
        thin = []
        for score in report.scores:
            if score.score is None:
                continue
            refs = set(score.evidenceIds)
            if not refs & self.touched:
                thin.append(score.dimensionId)
        if thin:
            return {'error': '以下维度给了分数，但没有读过任何它引用的证据：' + '、'.join(thin),
                    'hint': '先用 look 或 read 看过对应证据，再重新 finish；或依据已看过的证据重新判断该维度'}

        # A 1–3 score needs a concrete issue behind it.
        scored_low = {s.dimensionId for s in report.scores
                      if s.score is not None and s.score <= 3}
        recorded = {f.dimensionId for f in self.findings}
        missing = sorted(scored_low - recorded)
        if missing:
            return {'error': '以下维度被评为 1–3 分，但还没有记录具体问题：' + '、'.join(missing),
                    'hint': '先用 record 记录同维度的问题再 finish；没有具体问题就应改判为 4 分'}

        five_without_highlight = [s.dimensionId for s in report.scores
                                  if s.score == 5 and not s.highlight.strip()]
        if five_without_highlight:
            return {'error': '以下维度评为 5 分但没有写 highlight：' + '、'.join(five_without_highlight)}

        # Run the same contract the caller will apply, so a fixable problem comes
        # back as tool feedback instead of failing after the loop has ended.
        self.report = report
        try:
            validate_generated_review(self._assemble(report), self.evidence)
        except ValueError as exc:
            self.report = None
            return {'error': str(exc)[:300],
                    'hint': '按提示补齐证据或改判后重新 finish；只看过一部分证据就打分会被拒绝'}
        return {'finished': True, 'issues': len(self.findings),
                'scored': sum(1 for s in report.scores if s.score is not None)}

    # ------------------------------------------------------------ dispatch

    def _dispatch(self, call: ToolCall):
        table = {'index': self._tool_index, 'look': self._tool_look,
                 'read': self._tool_read, 'code': self._tool_code,
                 'skill': self._tool_skill, 'record': self._tool_record,
                 'finish': self._tool_finish}
        handler = table.get(call.tool)
        if handler is None:
            return {'error': '未知工具：' + call.tool, 'available': sorted(table)}
        try:
            return handler(dict(call.args or {}))
        except Exception as exc:
            # A malformed argument is a tool error the model can correct, not a
            # reason to abort the review. Validation messages are kept verbatim
            # because they name the offending field.
            return {'error': str(exc).split('\n')[1].strip() if '\n' in str(exc)
                    else str(exc)[:400], 'tool': call.tool}

    # ------------------------------------------------------------- prompt

    def _instructions(self):
        from judge_engine import evidence_priority
        rubric = json.dumps({'dimensions': TAXONOMY, 'scores': SCORE_TEXT,
                             'severity': SEVERITY_TEXT}, ensure_ascii=False)
        skill_note = ''
        if self.skill_bundle:
            ids = self.skill_bundle.get('refIds') or []
            protocol = self.skill_bundle.get('protocol') or ''
            skill_note = ('\n' + protocol +
                          '【设计师经验候选】本次预筛到 ' + str(len(ids)) +
                          ' 条经验（' + str(self.skill_bundle.get('name', '')) + ' ' +
                          str(self.skill_bundle.get('version', '')) + '）：' + '、'.join(ids) +
                          '。用 skill 工具读取全文，逐条核对成立条件；'
                          '条件不符就跳过，不要因为出现过就当成当前界面的问题。')
        return (
            '你是 UI 评审的 Critic。Judge 已经在浏览器里实际操作过页面并给出判断，'
            '你要独立核对证据，形成具体评论和十维分数。\n'
            'Judge 的判断只是参考、不是已验证事实：与证据不符时据实修正，并说明分歧。\n'
            + TOOL_MANUAL + skill_note + '\n【评审标准】\n' + rubric
            + (evidence_priority.GUIDANCE if evidence_priority.enabled() else ''))

    def _turn_content(self):
        state = {
            'inputId': self.payload.get('inputId', ''),
            'judgeVerdict': [
                {'dimensionId': s.get('dimensionId'), 'score': s.get('score'),
                 'reason': (s.get('rationale') or '')[:180]}
                for s in (self.judge_result.get('scores') or [])
            ] if self.transcript else '见下方 Judge 判断全文',
            'currentTurn': len(self.transcript) + 1,
            'budgetLeft': {'turns': self.max_turns - len(self.transcript),
                           'calls': self.max_calls - self.calls_used},
            'recordedFindings': [
                {'id': f'issue-{i}', 'dimensionId': f.dimensionId, 'title': f.title[:60]}
                for i, f in enumerate(self.findings, 1)
            ],
            'recentTurns': [t if i >= len(self.transcript[-TRANSCRIPT_TURNS:]) - FULL_TURNS else _compact_turn(t)
                            for i, t in enumerate(self.transcript[-TRANSCRIPT_TURNS:])],
        }
        calls_left = self.max_calls - self.calls_used
        turns_left = self.max_turns - len(self.transcript)
        if calls_left <= max(12, self.max_calls * 3 // 10) or turns_left <= 2:
            state['budgetWarning'] = (
                '预算即将用完：现在停止继续取证。本轮先用 record 记录已经发现的具体问题'
                '（1–3 分的维度必须有同维度问题），并在同一轮最后调用 finish 提交十维分数。'
                '证据偏弱就按现有证据判断并在 rationale 写明局限；再不 finish 本次评审会被兜底结果替代。')
        parts = []
        if not self.transcript:
            parts.append({'type': 'text', 'text':
                          '【证据索引】\n' + json.dumps(self._tool_index({}), ensure_ascii=False)})
            entries = self._entry_findings()
            if entries:
                # Deterministic click results the agent must verify; easy to miss inside a
                # measurement blob, so they are put in front once, with their evidence id.
                parts.append({'type': 'text', 'text':
                              '【同名入口实测（measure-dom，Playwright 逐个点击）——需逐条核对并决定是否记录问题】\n'
                              + '\n'.join(entries)})
            parts.append({'type': 'text', 'text':
                          '【Judge 的十维判断（参考，非事实）】\n' +
                          json.dumps(self.judge_result, ensure_ascii=False)[:6000]})
        parts.append({'type': 'text', 'text': json.dumps(state, ensure_ascii=False)})
        if self.pending_images:
            parts.extend(self.pending_images)
        return parts

    def _entry_findings(self):
        item = self.by_id.get('measure-dom')
        if not item:
            return []
        try:
            data = json.loads(item.get('content') or '{}')
        except ValueError:
            return []
        return list((data.get('desktop') or {}).get('same_label_entries') or [])[:6]

    # --------------------------------------------------------------- loop

    def run(self) -> dict:
        self._report_progress()
        while len(self.transcript) < self.max_turns:
            if self.clock() - self.started >= self.turn_seconds * self.max_turns:
                self.stop_reason = '达到总时间预算，评审未完成'
                break
            if self.calls_used >= self.max_calls:
                self.stop_reason = '达到工具调用预算，评审未完成'
                break
            content = self._turn_content()
            images = self.pending_images
            self.pending_images = []
            turn, last_exc = None, None
            for attempt in range(TURN_RETRIES + 1):
                try:
                    turn = self.ask(CriticTurn, self._instructions(), content,
                                    f'critic_harness_{len(self.transcript) + 1}'
                                    + (f'_retry{attempt}' if attempt else ''))
                    break
                except Exception as exc:
                    last_exc = exc
                    # 欠费、密钥错误等重试无用，直接停；超时和偶发格式错误再试一次
                    if _fatal(exc):
                        break
            if turn is None:
                self.pending_images = images
                self.stop_reason = '决策调用未完成：' + type(last_exc).__name__
                raise last_exc
            results, stop = [], False
            for call in turn.calls:
                if self.calls_used >= self.max_calls:
                    self.stop_reason = '达到工具调用预算，评审未完成'
                    stop = True
                    break
                self.calls_used += 1
                try:
                    outcome = self._dispatch(call)
                except Exception as exc:
                    outcome = {'error': str(exc)[:400], 'tool': call.tool}
                if isinstance(outcome, dict) and 'data' in outcome:
                    # Pixels travel as image content on the next request, not as
                    # text in the transcript.
                    self.pending_images.extend(self._image_parts(outcome))
                    outcome = {k: v for k, v in outcome.items() if k != 'data'}
                    outcome['attached'] = '本轮随下一次请求附上该截图'
                results.append({'tool': call.tool, 'args': call.args, 'result': outcome})
                if outcome.get('finished'):
                    stop = True
                    break
            self.transcript.append({'turn': len(self.transcript) + 1,
                                    'thought': turn.thought[:300],
                                    'calls': results})
            self._report_progress()
            if stop:
                break
        if self.report is None and not self.stop_reason:
            self.stop_reason = '轮次用尽仍未 finish'
        return self.result()

    def _report_progress(self):
        """Tell the caller how far the loop has come; never let reporting break the review."""
        if not self.progress:
            return
        done = self.report is not None
        frac = max(len(self.transcript) / self.max_turns, self.calls_used / self.max_calls)
        try:
            self.progress({
                'percent': 100 if done else round(min(95, 4 + 88 * frac), 1),
                'turn': len(self.transcript), 'maxTurns': self.max_turns,
                'calls': self.calls_used, 'maxCalls': self.max_calls,
                'finished': done,
                'findings': [{'dimensionId': f.dimensionId, 'title': f.title[:120],
                              'impactSeverity': f.impactSeverity,
                              'evidence': f.evidence, 'impact': f.impact, 'fix': f.fix,
                              'evidenceIds': list(f.evidenceIds)[:8],
                              'region': f.region.model_dump() if f.region else None}
                             for f in self.findings],
            })
        except Exception:
            pass

    def _image_parts(self, outcome):
        """Build the image part straight from bytes, matching image_part()'s format."""
        import base64
        import io
        from PIL import Image

        payload = outcome['data']
        with Image.open(io.BytesIO(payload)) as raw:
            picture = raw.convert('RGB')
            picture.thumbnail((LOOK_MAX_SIDE, LOOK_MAX_SIDE))
            buffer = io.BytesIO()
            picture.save(buffer, 'JPEG', quality=78, optimize=True)
        uri = 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
        return [{'type': 'text', 'text': '截图 ' + str(outcome.get('id'))},
                {'type': 'image_url', 'image_url': {'url': uri}}]

    # ------------------------------------------------------------- result

    def _assemble(self, report) -> dict:
        scores = []
        for item in report.scores:
            row = {'dimensionId': item.dimensionId, 'score': item.score,
                   'rationale': item.rationale, 'evidenceIds': list(item.evidenceIds)}
            if item.highlight:
                row['highlight'] = item.highlight
            if item.dimensionId == 'S1':
                row['assessmentBasis'] = item.assessmentBasis or (
                    'provided' if self.by_id.get('requirement') else 'inferred')
                if item.assumptions:
                    row['assumptions'] = list(item.assumptions)
            scores.append(row)
        issues = []
        for index, finding in enumerate(self.findings, 1):
            issues.append({
                'id': f'issue-{index}',
                'dimensionId': finding.dimensionId,
                'title': finding.title,
                'score': finding.score,
                'scoreRationale': finding.scoreRationale,
                'evidence': finding.evidence,
                'impact': finding.impact,
                'fix': finding.fix,
                'impactSeverity': finding.impactSeverity,
                'severityRationale': finding.severityRationale,
                'selector': finding.selector or '',
                'evidenceIds': list(finding.evidenceIds),
                'region': finding.region.model_dump() if finding.region else None,
                'regionReason': finding.regionReason or '',
            })
        return {
            'schemaVersion': SCHEMA,
            'scores': scores,
            'issues': issues,
            'summary': report.summary,
            'limitations': list(report.limitations),
            'criticHarness': {
                'turns': len(self.transcript),
                'calls': self.calls_used,
                'lookedAt': sorted(self.looked),
                'stopReason': self.stop_reason,
            },
        }

    def result(self) -> dict:
        return self._assemble(self.report) if self.report is not None else {}


def critic_harness_enabled() -> bool:
    return os.getenv('UI_JUDGE_CRITIC_HARNESS', '').strip().lower() in ('1', 'true', 'yes', 'on')


def run_critic_harness(ask, payload, evidence, judge_result, *, skill_bundle=None,
                       evidence_dir=None, progress=None) -> dict:
    """Run the loop and enforce the existing output contract."""
    harness = CriticHarness(ask, payload, evidence, judge_result,
                            skill_bundle=skill_bundle, evidence_dir=evidence_dir,
                            progress=progress)
    try:
        raw = harness.run()
    except Exception as exc:
        # 单轮调用失败不应让整次评审作废；保留已记录的问题，十维分数走兜底。
        harness.stop_reason = harness.stop_reason or ('决策调用未完成：' + type(exc).__name__)
        raw = {}
    if not raw:
        # 先让 Critic 用已经看过的证据自己收尾出分，失败了才沿用 Judge 分数
        raw = _forced_finish(harness)
    if not raw:
        raw = _fallback_review(harness, evidence, judge_result)
    return validate_generated_review(raw, evidence)


FORCED_FINISH_ATTEMPTS = int(os.getenv('UI_JUDGE_CRITIC_FORCED_FINISH', '2'))


def _forced_finish(harness) -> dict:
    """The loop ran out of turns, calls or time. Ask once more for finish only.

    The same _tool_finish checks apply, so scores still have to rest on evidence the
    model actually read, and 1–3 scores still need a recorded issue. If the model
    cannot pass them, the caller falls back to Judge's scores.
    """
    reason = harness.stop_reason or '未完成'
    feedback = ''
    for attempt in range(FORCED_FINISH_ATTEMPTS):
        content = harness._turn_content()
        content.append({'type': 'text', 'text':
            '【必须现在结束】工具循环已停止（' + reason + '）。不要再调用 look / read / code / skill。'
            '本轮先用 record 记录你在已读证据里已经确认的具体问题（每条一个 record 调用，'
            '1–3 分的维度必须有同维度问题），最后一个调用必须是 finish，给出 S1–S5、D1–D5 全部十维分数，'
            '每项 1–5 整数，不允许 null。不要因为来不及记录就把有问题的维度改成 4 分。'
            '只能引用你已经读过的证据：' + '、'.join(sorted(harness.touched)) + '。'
            '已记录问题的维度：' + ('、'.join(sorted({f.dimensionId for f in harness.findings})) or '无') +
            '。证据偏弱时按已看过的内容判断，并在 rationale 写明局限。'
            + (('\n上一次 finish 被拒绝：' + feedback) if feedback else '')})
        try:
            turn = harness.ask(CriticTurn, harness._instructions(), content,
                               f'critic_harness_finish_{attempt + 1}')
        except Exception as exc:
            if _fatal(exc):
                return {}
            feedback = '调用失败：' + type(exc).__name__
            continue
        for call in turn.calls:
            if call.tool == 'record':
                harness._dispatch(call)
        finish = next((c for c in turn.calls if c.tool == 'finish'), None)
        if finish is None:
            feedback = '没有调用 finish'
            continue
        outcome = harness._dispatch(finish)
        if isinstance(outcome, dict) and outcome.get('finished'):
            harness.stop_reason = reason + '；已强制收尾出分'
            raw = harness.result()
            raw['limitations'] = list(raw.get('limitations') or []) + [
                'Critic 工具循环未正常结束（' + reason + '），十维分数为强制收尾时依据已读证据给出。']
            return raw
        feedback = str((outcome or {}).get('error') or outcome)[:300]
    return {}


def _fallback_review(harness, evidence, judge_result) -> dict:
    """Critic 工具循环没有 finish 时的兜底：沿用 Judge 的分数并如实标注，需人工复核。"""
    ids = {e['id'] for e in evidence}
    judge = {s.get('dimensionId'): s for s in ((judge_result or {}).get('scores') or [])
             if isinstance(s, dict)}
    recorded = {f.dimensionId for f in harness.findings}
    default_ref = 'requirement' if 'requirement' in ids else sorted(ids)[0]
    reason = harness.stop_reason or '未产出结果'
    scores, carried = [], []
    for did in DIMS:  # 按维度表顺序：S1–S5、D1–D5
        j = judge.get(did) or {}
        value = j.get('score') if type(j.get('score')) is int and j.get('score') in SCORE_TEXT else 4
        if value <= 3 and did not in recorded:
            # 1–3 分须有同维度问题。过去这里把分数抬成 4，导致“沿用 Judge”实际变成全 4 分；
            # 现在保留 Judge 的分数，并把 Judge 自己的理由作为一条明确标注来源的问题带过来。
            carried.append((did, value, j))
        highlight = j.get('highlight') if isinstance(j.get('highlight'), str) else ''
        if value == 5 and not highlight.strip():
            value = 4
        refs = [r for r in (j.get('evidenceIds') or []) if r in ids] or [default_ref]
        has_requirement = 'requirement' in ids
        if did == 'S1' and has_requirement and 'requirement' not in refs:
            refs.append('requirement')
        row = {'dimensionId': did, 'score': value, 'evidenceIds': refs,
               'rationale': '兜底评分：Critic 工具循环未完成（' + reason + '），沿用 Judge 判断，'
                            '未经 Critic 独立核对，需人工复核。Judge 理由：' + ((j.get('rationale') or '无')[:300])}
        if highlight.strip() and value == 5:
            row['highlight'] = highlight
        if did == 'S1':
            row['assessmentBasis'] = 'provided' if has_requirement else 'inferred'
            if not has_requirement:
                row['assumptions'] = ['兜底：按页面用途推断，未经 Critic 独立核对']
        scores.append(row)
    report = FinalReport.model_validate({
        'scores': scores, 'summary': '',
        'limitations': ['Critic 工具循环未完成（' + reason + '）：十维分数沿用 Judge 判断，'
                        '仅保留循环中已记录的具体问题，需人工复核。']
                       + (['以下维度的问题条目直接取自 Judge 的评分理由，未经 Critic 核对：'
                           + '、'.join(d for d, _, _ in carried)] if carried else [])})
    harness.report = report
    raw = harness.result()
    for did, value, j in carried:
        refs = [r for r in (j.get('evidenceIds') or []) if r in ids] or [default_ref]
        basis = (j.get('rationale') or '').strip() or 'Judge 未给出理由'
        raw['issues'].append({
            'id': f'issue-judge-{did}',
            'dimensionId': did,
            'title': f'（取自 Judge，未经 Critic 核对）{did} 评为 {value} 分的依据',
            'score': None,
            'scoreRationale': '兜底条目：Critic 未完成，本条未单独评分，需人工复核。',
            'evidence': basis[:600],
            'impact': '见 Judge 理由；Critic 未完成独立核对，影响程度待人工确认。',
            'fix': '待人工复核后补充具体改善建议。',
            'impactSeverity': '中等',
            'severityRationale': '兜底暂定：Judge 不提供单条严重度，Critic 未完成核对，需人工确认。',
            'selector': '',
            'evidenceIds': refs,
            'region': None,
            'regionReason': 'Critic 未完成，未进行截图框选。',
        })
    return raw
