"""Designer experience retrieval for the harness Critic (designer-ui-critic v2).

The v2 package is a library plus a reading protocol, not a search function: its
SKILL.md asks the reader to scan an index, pick candidates by meaning, then read
each one's applicability conditions. A single-pass critic call cannot browse, so
this adapter does the candidate selection up front and hands over the complete
records. The model still decides applicability itself, which is the step the
skill insists on and the one that cannot be automated.

Nothing here scores a UI or edits a critic. It only narrows 209 experiences to a
readable shortlist and states what must not be claimed.
"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

SKILL = Path(__file__).with_name('skills') / 'designer-ui-critic-v2'

# S1–S5 are the non-interactive dimensions, D1–D5 the interactive ones. The
# skill's own codes (N-L2-*/I-L2-*) label the same ten categories in the same
# order, so a dimension maps to exactly one code.
DIMENSION_CODES = {
    'S1': 'N-L2-1', 'S2': 'N-L2-2', 'S3': 'N-L2-3', 'S4': 'N-L2-4', 'S5': 'N-L2-5',
    'D1': 'I-L2-1', 'D2': 'I-L2-2', 'D3': 'I-L2-3', 'D4': 'I-L2-4', 'D5': 'I-L2-5',
}
NON_INTERACTIVE = ('S1', 'S2', 'S3', 'S4', 'S5')

RECORD_FIELDS = ('id', 'experience', 'status', 'l1', 'l2_code', 'l2_label',
                 'l2_reason', 'applicability', 'designers', 'apps')


def skill_version():
    """Read the version from SKILL.md front matter so a package swap is reflected everywhere."""
    m = re.search(r'^\s*version:\s*"?([\w.\-]+)"?', (SKILL / 'SKILL.md').read_text(encoding='utf-8'), re.M)
    return m.group(1) if m else 'unknown'


# 2.3.0 的评审顺序，压缩成工具循环里也能照做的步骤。完整原文仍随单次调用路径下发。
HARNESS_PROTOCOL = (
    '【设计师评价流程（designer-ui-critic v2.3）】按顺序做，不要跳步：\n'
    '1. 先客观描述页面：任务与场景、内容与结构、元素与操作、当前状态。只写“有什么、怎么呈现”，'
    '这一步不写优缺点。在 thought 里用 O1、O2… 编号记下关键观察。\n'
    '2. 在读任何经验之前，独立给一轮 critic，用 F1、F2… 编号，依据只能是当前界面。\n'
    '3. 再按页面描述（O 编号对应的任务、内容、元素、状态）挑候选经验，用 skill 工具读全文。'
    '选经验的依据是页面特征，不是第一轮结论，也不要只挑支持第一轮结论的经验。\n'
    '4. 逐条核对经验的成立条件：条件符合且有当前证据才采用；条件不符就跳过；缺信息就当作待检查，不计为问题。\n'
    '5. 把第一轮 critic 和经验带来的新判断放在一起，用同一标准筛选：观察准确吗、判断成立吗、和别的条目重复吗。'
    '没有对应经验不构成删除理由，有经验支持也不自动保留。\n'
    '6. 只把筛选后成立的负向问题用 record 记录；经验是历史访谈，不能当作当前页面证据，'
    'evidenceIds 只放当前页面的证据 ID。写法要点名对象、位置和问题，给出具体改法，不写空泛术语。\n'
)


def _rows():
    path = SKILL / 'references/experiences.jsonl'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _bigrams(text):
    """Chinese text has no spaces; overlapping character pairs work as terms."""
    cleaned = re.sub(r'\s+', '', text or '')
    return {cleaned[i:i + 2] for i in range(len(cleaned) - 1)} if len(cleaned) > 1 else set()


def _record_text(row):
    apply = row.get('applicability') or {}
    return ' '.join(str(part) for part in (
        row.get('experience', ''), apply.get('scenario', ''), apply.get('object', ''),
        apply.get('condition', ''), row.get('l2_label', ''),
    ))


def _source_summaries(row, limit=3):
    """Keep the conditions and contrary notes, drop bulk."""
    out = []
    for item in (row.get('source_summaries') or [])[:limit]:
        out.append({k: item.get(k) for k in
                    ('id', 'context', 'critic', 'polarity', 'needs_source_clarification')})
    return out


def prepare_skill(judgment, max_refs=10):
    """Shortlist experiences using the Judge's own observations as the query.

    Weighting follows the Judge's scores: dimensions it rated below 4 are the ones
    the critic must look at hardest, so experiences for those codes outrank the
    rest. A shortlist is a reading list, never a verdict.
    """
    rows = _rows()
    scores = judgment.get('scores') or []
    observations = [(s.get('dimensionId'), s.get('score'), s.get('rationale') or '')
                    for s in scores if s.get('rationale')]
    flagged = {dim for dim, score, _ in observations if isinstance(score, int) and score < 4}
    query = _bigrams(' '.join(text for _, _, text in observations))

    ranked = []
    for row in rows:
        overlaps = len(query & _bigrams(_record_text(row)))
        if not overlaps:
            continue
        code = row.get('l2_code') or ''
        priority = 0.0
        for dim, flagged_code in DIMENSION_CODES.items():
            if flagged_code != code:
                continue
            priority = 2.0 if dim in flagged else 0.5
        category_bonus = 0.0
        if flagged:
            wants_interactive = not flagged <= set(NON_INTERACTIVE)
            if (row.get('l1') == '交互') == wants_interactive:
                category_bonus = 0.3
        ranked.append((overlaps + priority * 3 + category_bonus, row))

    ranked.sort(key=lambda pair: (-pair[0], pair[1].get('id', '')))
    chosen = [row for _, row in ranked[:max_refs]]
    ids = [row.get('id') for row in chosen]

    package = ('SKILL.md', 'references/writing.md', 'references/experiences.jsonl',
               'references/taxonomy.json', 'scripts/experience.py')
    hashes = {name: hashlib.sha256((SKILL / name).read_bytes()).hexdigest()
              for name in package if (SKILL / name).is_file()}

    return {
        'name': 'designer-ui-critic-v2',
        'version': skill_version(),
        'packageHashes': hashes,
        'candidates': len(ranked),
        'flaggedDimensions': sorted(flagged),
        'records': [{k: deepcopy(v) for k, v in row.items() if k in RECORD_FIELDS}
                    | {'source_summaries': _source_summaries(row)}
                    for row in chosen],
        'refIds': ids,
        'protocol': HARNESS_PROTOCOL,
        'limits': [
            '候选由关键词与Judge观察预筛，不是适用性判断；是否成立由Critic逐条核对条件。',
            '经验是历史访谈整理，不是当前页面证据，不能放进scores或issues的evidenceIds。',
            '候选命中不等于发现问题；当前设计已妥善处理时，可以给正向评价。',
            '未打开 interviews 原话与历史页面，只使用技能包内的经验、条件与来源摘要。',
        ],
    }


def skill_instructions(bundle):
    records = json.dumps({'records': bundle['records'], 'limits': bundle['limits']},
                         ensure_ascii=False)
    taxonomy = json.loads((SKILL / 'references/taxonomy.json').read_text(encoding='utf-8'))
    codes = {code: label for group in taxonomy['taxonomies'].values()
             for code, label in ((item['code'], item['label']) for item in group)}
    return (
        '\n【本轮额外应用：designer-ui-critic v2（设计师评价）】\n'
        + (SKILL / 'SKILL.md').read_text(encoding='utf-8')
        + '\n【表达规则全文】\n' + (SKILL / 'references/writing.md').read_text(encoding='utf-8')
        + '\n【技能包L2编码对照，仅作组织标签，评分仍用本demo的S1–S5、D1–D5】\n'
        + json.dumps(codes, ensure_ascii=False)
        + '\n【已按当前Judge观察预筛的经验候选，需逐条核对条件】\n' + records
        + '\n【接入本demo的输出约定】'
        '保留原 critic-review/1.0 的完整十维 scores 与 issues 协议；issues 仍只放需要修改的负向问题，'
        '不要为把优点放进 issues 而制造缺陷。'
        '另外输出 designerCritiques 数组承载本技能的最终评价（包括有依据的优点和问题），每项必须含 '
        'title、context、obs、critic、direction（正向/负向/正负都有/未明确）、'
        'category（交互或非交互，单选）、evidenceIds（当前证据ID数组）、'
        'refIds（本次给出的候选经验ID数组，无适用经验时[]）、'
        'refUse（说明该经验的应用条件如何在当前界面成立；不适用则写"当前界面观察"）。'
        '负向项用 issueId 关联对应 issues 条目。'
        '经验属于历史访谈，不是当前页面证据；不得因历史设计师说过就认定当前UI有同样问题。'
        '逐条比较 experience、applicability.condition、source_summaries 与 limits；'
        '反证或指代不明时收窄或不用该经验。'
        'scores/issues 的 dimensionId 只能使用 S1–S5、D1–D5，不要使用 N-L2-*/I-L2-* 作为维度字段。'
        '不要复制冗长引文；用自己的简洁判断附 ref ID。'
        '最后按 writing.md 自查一次事实、引用、方向、重复评论和表达，返回最终JSON即可。'
    )


def validate_skill_review(raw, bundle, evidence):
    items = raw.get('designerCritiques')
    if not isinstance(items, list) or not items:
        raise ValueError('skill评审缺少designerCritiques最终评价')
    refs = set(bundle['refIds'])
    eids = {e['id'] for e in evidence}
    issues = {i['id'] for i in raw.get('issues', [])}
    for item in items:
        if not isinstance(item, dict) or any(
                not isinstance(item.get(k), str) or not item[k].strip()
                for k in ('title', 'context', 'obs', 'critic', 'refUse')):
            raise ValueError('skill评价须保留title/context/obs/critic/refUse')
        if item.get('direction') not in ('正向', '负向', '正负都有', '未明确'):
            raise ValueError('skill评价方向不符合协议')
        if item.get('category') not in ('交互', '非交互'):
            raise ValueError('skill评价类别不符合协议')
        if not isinstance(item.get('refIds'), list) or any(r not in refs for r in item['refIds']):
            raise ValueError('skill引用了未提供的候选经验ID')
        if (not isinstance(item.get('evidenceIds'), list) or not item['evidenceIds']
                or any(e not in eids for e in item['evidenceIds'])):
            raise ValueError('skill评价缺少当前页面的有效证据')
        if item['direction'] == '负向' and item.get('issueId') not in issues:
            raise ValueError('skill负向评价须关联实际issueId')
    return raw
