import json
import unittest
from unittest.mock import patch

from judge_engine import evidence_split as split, pipeline
from judge_engine.schemas import Score
from review_contract import SCHEMA
from test_judge_logic import exploration


class EvidenceSplitTests(unittest.TestCase):
    def test_judge_separates_requests_and_filters_references(self):
        def ask(llm, schema, instructions, content, stage, **kwargs):
            code = stage.endswith('_code')
            ids = split.CODE_IDS if code else split.RUNTIME_IDS
            text = ' '.join(x.get('text', '') for x in content)
            self.assertEqual('CODE_MARKER' in text, code)
            self.assertEqual('RUNTIME_MARKER' in text, not code)
            self.assertEqual(any(x['type'] == 'image_url' for x in content), not code)
            return schema(scores=[Score(dimension=d['name'], score=4, reason='test',
                                        evidence_ids=['html', 'T01_S01']) for d in split.dimensions(ids)])

        ex = exploration()
        ex['task_results'][0]['states'][1]['text'] = 'RUNTIME_MARKER'
        with patch.dict('os.environ', {'UI_REVIEW_SPLIT_EVIDENCE': '1'}), \
             patch.object(pipeline, 'image_part', return_value={'type': 'image_url'}), \
             patch.object(pipeline, '_ask', side_effect=ask) as calls:
            out = pipeline.l2_judge(None, 'requirement', ex, '<p>CODE_MARKER</p>')
        self.assertEqual(calls.call_count, 2)
        code_names = {d['name'] for d in split.dimensions(split.CODE_IDS)}
        for score in out['scores']:
            want = ['html'] if score['dimension'] in code_names else ['T01_S01']
            self.assertEqual(score['evidence_ids'], want)

    def test_critic_separates_requests_and_rejects_cross_group_reference(self):
        evidence = [{'id': 'html', 'kind': 'html', 'content': 'digest'},
                    {'id': 'requirement', 'kind': 'requirement', 'content': 'task'},
                    {'id': 'measure-dom', 'kind': 'measurement', 'content': 'measurement'},
                    {'id': 'runtime-1', 'kind': 'runtime', 'content': 'result',
                     'hasImage': True, 'dataUrl': 'image'}]

        def ask(instructions, content, suffix):
            code = suffix == 'code'
            ids = split.CODE_IDS if code else split.RUNTIME_IDS
            rows = {e['id']: e for e in json.loads(content[0]['text'])['evidence']}
            self.assertEqual(set(rows), {'html', 'requirement'} if code else {'requirement', 'runtime-1'})
            if code:
                self.assertEqual(rows['html']['content'], 'full source')
            self.assertEqual(any(x['type'] == 'image_url' for x in content), not code)
            return {'schemaVersion': SCHEMA, 'scores': [
                {'dimensionId': d, 'score': 4, 'rationale': 'test',
                 'evidenceIds': ['requirement' if d == 'S1' else 'html' if code else 'runtime-1']}
                for d in ids], 'issues': []}

        out = split.critic_groups(ask, {'html': 'full source'}, evidence)
        self.assertEqual(len(out['scores']), 10)
        self.assertEqual(out['evidenceMode'], 'split-code-runtime')

        def bad_ask(instructions, content, suffix):
            out = ask(instructions, content, suffix)
            if suffix == 'code':
                out['scores'][1]['evidenceIds'] = ['runtime-1']
            return out

        with self.assertRaisesRegex(ValueError, '未提供的证据'):
            split.critic_groups(bad_ask, {'html': 'full source'}, evidence)
