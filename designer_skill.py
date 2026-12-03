"""Local retrieval adapter for the user's unchanged designer-ui-critic skill."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import re

SKILL = Path(__file__).with_name('skills') / 'designer-ui-critic'


def _read_package():
    spec = importlib.util.spec_from_file_location('designer_ref_search', SKILL / 'scripts/search_refs.py')
    search = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(search)
    records = [json.loads(line) for line in (SKILL / 'references/records.jsonl').read_text().splitlines() if line.strip()]
    return search, records


def prepare_skill(judgment, max_refs=6):
    """Search each current observation, then fetch complete eligible records.

    Search ranking is not applicability validation. The Critic must compare
    current evidence with full quotes, conditions and contrary UI audit data.
    """
    search, rows = _read_package()
    byid = {r['id']: r for r in rows}
    queries, candidates, ranks = [], [], {}
    for score in judgment.get('scores', []):
        observation = score.get('rationale', '')
        if not observation:
            continue
        # A short query derived solely from this run's Judge observations, not
        # expected labels, past critics, or the interview reference answers.
        words = re.sub(r'[\s，。；：、（）()\[\]"“”]+', ' ', observation).strip().split()
        query = ' '.join(words[:4])[:110]
        category = '交互' if score['dimensionId'] in ('D2', 'D3', 'D4', 'D5') else '非交互'
        matches = search.search(rows, query, category=category, limit=4)
        queries.append({'dimensionId': score['dimensionId'], 'query': query, 'category': category})
        candidates.append({'query': query, 'matches': matches})
        for rank, match in enumerate(matches):
            row = byid[match['id']]
            if row.get('needs_source_clarification'):
                continue
            ranks[row['id']] = ranks.get(row['id'], 0) + 1 / (rank + 1)
    selected = sorted(ranks, key=lambda key: (-ranks[key], key))[:max_refs]
    records = [deepcopy(byid[key]) for key in selected]
    files = ['SKILL.md', 'references/writing.md', 'references/records.jsonl', 'scripts/search_refs.py']
    hashes = {name: hashlib.sha256((SKILL / name).read_bytes()).hexdigest() for name in files}
    return {'name': 'designer-ui-critic', 'packageHashes': hashes,
            'queries': queries, 'searchSummaries': candidates, 'records': records,
            'limits': ['未打开历史DOCX或历史UI，只使用技能包中原话、条件及既有反证',
                       '检索相关不等于适用；待澄清记录不提供给模型；最终引用由Critic判断']}


def skill_instructions(bundle):
    # Source paths are useful locally but neither useful nor necessary model input.
    records = []
    for row in bundle['records']:
        record = {k: deepcopy(v) for k, v in row.items() if k not in ('source_docx', 'designer')}
        if isinstance(record.get('ui_mapping'), dict):
            record['ui_mapping'] = {k: v for k, v in record['ui_mapping'].items()
                                    if k in ('status', 'case_id', 'app_name', 'side', 'routes', 'region',
                                             'basis', 'caveat', 'historical_exact_screen_verified')}
        records.append(record)
    return ('\n【本轮额外应用：designer-ui-critic】\n' + (SKILL / 'SKILL.md').read_text() +
            '\n【表达规则全文】\n' + (SKILL / 'references/writing.md').read_text() +
            '\n【已按当前Judge观察检索并读取原话的历史经验】\n' +
            json.dumps({'records': records, 'limits': bundle['limits']}, ensure_ascii=False) +
            '\n【接入本demo的输出约定】保留原critic-review/1.0的完整十维scores与issues协议。'
            'issues仍用于负向具体问题；不要为把优点放进issues而制造缺陷。'
            '另外输出designerCritiques数组承载本技能的最终评价（包括有依据的优点和问题），每项必须含'
            'title、context、obs、critic、direction（正向/负向/正负都有/未明确）、'
            'category（交互或非交互，单选）、evidenceIds（当前证据ID数组）、'
            'refIds（本次提供的适用HWD ID数组，无适用经验时[]）、refUse（解释经验条件如何适用，'
            '没有适用经验则写“当前界面观察”）。负向项用issueId关联对应issues条目。'
            '经验属于历史访谈，不是当前页面证据，不可放进scores或issues的evidenceIds；'
            '不得因历史设计师说过就认定当前UI也有同样问题。逐条比较source_quotes、ui_audit、'
            'additional_context、ui_mapping.caveat和适用条件；反证或指代不明时收窄或不用该经验。'
            '引用ID只来自给出的records；不声称已打开原始DOCX/历史画面。'
            '不要复制冗长引文；用自己的简洁判断附ref ID。最后自行检查一次事实、引用、方向、'
            '重复评论和表达，返回最终JSON即可。')


def validate_skill_review(raw, bundle, evidence):
    items = raw.get('designerCritiques')
    if not isinstance(items, list) or not items:
        raise ValueError('skill评审缺少designerCritiques最终评价')
    refs = {r['id'] for r in bundle['records']}
    eids = {e['id'] for e in evidence}
    issues = {i['id'] for i in raw.get('issues', [])}
    for item in items:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip()
                                           for k in ('title', 'context', 'obs', 'critic', 'refUse')):
            raise ValueError('skill评价须保留title/context/obs/critic/refUse')
        if item.get('direction') not in ('正向', '负向', '正负都有', '未明确') or item.get('category') not in ('交互', '非交互'):
            raise ValueError('skill评价方向或类别不符合协议')
        if not isinstance(item.get('refIds'), list) or any(r not in refs for r in item['refIds']):
            raise ValueError('skill引用了未检索或待澄清的经验ID')
        if not isinstance(item.get('evidenceIds'), list) or not item['evidenceIds'] or any(e not in eids for e in item['evidenceIds']):
            raise ValueError('skill评价缺少当前页面的有效证据')
        if item['direction'] == '负向' and item.get('issueId') not in issues:
            raise ValueError('skill负向评价须关联实际issueId')
    return raw
