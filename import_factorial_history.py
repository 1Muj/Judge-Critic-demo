"""Publish completed local experiment artifacts to demo history without model calls."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import uuid

from review_contract import RUBRIC_VERSION, TAXONOMY, normalize_report_metadata

PROJECT = Path(__file__).resolve().parent
EXPERIMENT = PROJECT.parent / 'outputs/critic-skill-factorial-20261123'
HISTORY = PROJECT.parent / 'outputs/critic_live_reviews'
LABELS = {'v1': 'V1', 'v2': 'V2', 'v1-skill': 'V1 + Skill', 'v2-skill': 'V2 + Skill'}
NAMES = {'takeout': '附近外卖 · 交付对照', 'course': '大学选课 · 交付对照'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    if read(EXPERIMENT / 'experiment.json')['status'] != 'completed':
        raise ValueError('Only completed experiments may be published')
    published = []
    for case, name in NAMES.items():
        payload = read(EXPERIMENT / 'inputs' / (case + '.json'))
        for arm, label in LABELS.items():
            source = EXPERIMENT / 'results' / case / arm
            attempt = read(source / 'attempt.json')
            if attempt['status'] != 'completed' or not attempt.get('schemaValid'):
                raise ValueError(f'Incomplete result: {case}/{arm}')
            version = arm.split('-')[0]
            judge_dir = EXPERIMENT / 'judges' / case / version
            output = read(source / 'workflow/result.json')
            judgment = read(judge_dir / 'judge-result.json')
            manifest = read(judge_dir / 'bridge-manifest.json')
            run_id = uuid.uuid5(uuid.NAMESPACE_URL, f'critic-factorial-20261123/{case}/{arm}').hex
            folder = HISTORY / run_id
            if folder.exists():
                existing = read(folder / 'context.json')
                if existing.get('experimentSource') != str(source):
                    raise ValueError('History identity conflict')
                published.append({'case': case, 'arm': arm, 'id': run_id})
                continue
            staging = HISTORY / ('.import-' + run_id)
            if staging.exists():
                shutil.rmtree(staging)
            (staging / 'target').mkdir(parents=True)
            (staging / 'target/index.html').write_text(payload['html'], encoding='utf-8')
            write(staging / 'context.json', {
                'inputId': payload['inputId'], 'name': name + ' · ' + label,
                'requirement': payload.get('generationPrompt', ''), 'task': '',
                'agentWorkflow': 'judge-critic', 'model': attempt['model'],
                'logicVersion': version, 'criticSkill': 'designer-ui-critic' if 'skill' in arm else None,
                'experimentSource': str(source), 'importedArtifact': True,
            })
            write(staging / 'job.json', {'startedAt': attempt['endedAt'], 'cancelled': False, 'mode': 'imported'})
            write(staging / 'workflow/judge-result.json', judgment)
            write(staging / 'judge-result.json', judgment)
            write(staging / 'actions.json', manifest['actions'])
            write(staging / 'sequences.json', [])
            files = set(manifest['screenshots'].values())
            files.update(x[k] for x in manifest['actions'] for k in ('before', 'after') if x.get(k))
            for filename in files:
                if Path(filename).name != filename:
                    raise ValueError('Unsafe artifact name')
                shutil.copy2(judge_dir / filename, staging / filename)
            raw = deepcopy(output['criticResult'])
            normalize_report_metadata(raw)
            raw.update(
                inputId=payload['inputId'], reviewId=run_id, model=attempt['model'],
                rubricVersion=RUBRIC_VERSION, rubricSnapshot=TAXONOMY,
                reviewedAt=attempt['endedAt'], evidenceCatalog=output['evidenceCatalog'],
                agentWorkflow={'version': output['version'], 'runId': run_id,
                               'order': ['judge', 'critic'], 'judgeResult': judgment},
                coverage=judgment.get('coverage', []),
                limitations=judgment.get('limitations', []),
                experiment={'case': case, 'arm': arm, 'label': label, 'source': str(source)},
                executorFacts=['2026-11-23 对比实验的真实已完成结果；导入历史未调用模型。',
                               '同版本带 Skill 与无 Skill 共用一次 Judge，分别运行 Critic。'],
            )
            write(staging / 'review.json', raw)
            write(staging / 'status.json', {'status': 'draft_returned', 'model': attempt['model'], 'error': None})
            write(staging / 'progress.json', {'phase': 'completed', 'message': '已导入完成的 Judge 与 Critic 实验结果。'})
            shutil.copy2(source / 'critic-result.json', staging / 'critic-original.json')
            staging.rename(folder)
            published.append({'case': case, 'arm': arm, 'id': run_id})
    write(EXPERIMENT / 'history-import.json', {'runs': published})
    print(json.dumps(published, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
