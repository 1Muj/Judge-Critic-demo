"""One-off migration: dimension codes D1–D10 → S1–S5 (非交互) + D1–D5 (交互).

Every whole-token occurrence is rewritten in a single regex pass, so the old D1
(now S1) and the old D6 (now D1) can never be confused mid-replacement.
Ranges written as text are rewritten first (D1–D10 → S1–S5、D1–D5 …).

Usage:
  python scripts/rename_dimensions.py --dry-run   # show counts only
  python scripts/rename_dimensions.py             # apply
"""
import json
import re
import sys
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
OUTPUTS = PROJ.parent / 'outputs'

OLD_TO_NEW = {f'D{i}': f'S{i}' for i in range(1, 6)} | {f'D{i}': f'D{i - 5}' for i in range(6, 11)}

# 文字里的范围写法，先于单个编号替换
RANGES = [
    (r'D1\s*[–\-~～至到]\s*D10', 'S1–S5、D1–D5'),
    (r'D1\s*[–\-~～至到]\s*D5', 'S1–S5'),
    (r'D6\s*[–\-~～至到]\s*D10', 'D1–D5'),
    (r'D7\s*[–\-~～至到]\s*D10', 'D2–D5'),
    (r'D1-D10', 'S1–S5、D1–D5'),
]
# 不能误伤的上下文：CSS/颜色值、十六进制、更长的标识符
TOKEN = re.compile(r'(?<![A-Za-z0-9_#\-])D(10|[1-9])(?![0-9A-Za-z_]|\.(?:png|jpe?g|webp|json)\b)')


def convert_text(text):
    # 范围先换成占位符，单个编号替换完再还原，避免“D1–D5”被二次替换
    held = []
    def hold(new):
        held.append(new)
        return f'\x00{len(held) - 1}\x00'
    for pat, new in RANGES:
        text = re.sub(pat, lambda m, new=new: hold(new), text)
    text = TOKEN.sub(lambda m: OLD_TO_NEW['D' + m.group(1)], text)
    return re.sub(r'\x00(\d+)\x00', lambda m: held[int(m.group(1))], text)


CODE_FILES = [
    'review_contract.py', 'critic_harness.py', 'designer_skill_v2.py', 'designer_skill.py',
    'judge_engine/pipeline.py', 'judge_demo_adapter.py', 'agent_workflow.py', 'run_gpt_browser_pilot.py',
    'delivery_visual_review.py', 'export_share.py', 'run_opus_computer_use.py', 'scripts/critic_variance.py',
    'dist/app.js', 'dist/critic-view.js', 'dist/live.js', 'dist/result-view.js', 'dist/review.js',
    'dist/roles.js', 'dist/comparison.js', 'dist/records.js', 'dist/index.html',
    'dist/assets/l2-taxonomy.json',
    'tests/test_critic_harness.py', 'tests/test_designer_skill_v2.py', 'tests/test_review_profiles_skill.py',
    'tests/test_agent_workflow.py', 'tests/test_judge_bridge.py', 'tests/test_judge_logic.py',
    'tests/test_harness.py', 'tests/test_shared_visual_context.py',
]


def convert_json(value):
    """Rewrite codes inside saved records: ids, references in text, dict keys."""
    if isinstance(value, dict):
        return {convert_text(k) if TOKEN.fullmatch(k) else k: convert_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [convert_json(v) for v in value]
    if isinstance(value, str):
        return convert_text(value)
    return value


def record_files():
    roots = [OUTPUTS / 'critic_live_reviews', OUTPUTS / 'case-batch']
    names = {'review.json', 'judge-result.json', 'critic.json', 'critic-draft.json',
             'critic-progress.json', 'result.json', 'input.json', 'export.json'}
    for root in roots:
        if root.is_dir():
            for path in root.rglob('*.json'):
                if path.name in names or path.parent.name == 'workflow':
                    yield path


def main(dry):
    changed = 0
    for rel in CODE_FILES:
        path = PROJ / rel
        if not path.is_file():
            continue
        old = path.read_text(encoding='utf-8')
        new = convert_text(old)
        if new != old:
            changed += 1
            n = len(TOKEN.findall(old))
            print(f'  code  {rel}: {n} 处')
            if not dry:
                path.write_text(new, encoding='utf-8')
    records = 0
    for path in record_files():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        new = convert_json(data)
        if new != data:
            records += 1
            if not dry:
                path.write_text(json.dumps(new, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'代码文件 {changed} 个，记录文件 {records} 个' + ('（预演，未写入）' if dry else ''))


if __name__ == '__main__':
    main('--dry-run' in sys.argv)
