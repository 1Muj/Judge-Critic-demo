"""Mirror case-batch runs into the records directory the web UI reads, live.

Each case under outputs/case-batch/<name> becomes one record under
outputs/critic_live_reviews/<id>. While a case is running the record shows as
"评审中" with Judge / Critic progress; once critic.json exists it becomes a normal
completed record with scores, issues and screenshots.

Usage:
  python scripts/sync_batch_to_ui.py            # sync once
  python scripts/sync_batch_to_ui.py --watch    # keep syncing every 30s
"""
import hashlib
import json
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ))
BATCH = PROJ.parent / 'outputs/case-batch'
RUNS = PROJ.parent / 'outputs/critic_live_reviews'
CASES_ROOT = Path('/Users/muj666/Documents/deepseek-harness/default-workspace/cases_zip/未命名文件夹')
CASES = ['11.24-50个-1/M37-1-qwen3.8-max', '11.24-50个-2/M32-5-claude-opus-5-5',
         '11.24-50个-1/M38-3-deepseek-v4.1-flash', '11.24-50个-1/M40-2-kimi-k3',
         '11.24-50个-1/M36-1-gpt-6.1-sol']


def read(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def save(path, data):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def title_of(case_dir):
    req = case_dir / '生成输入.txt'
    if req.is_file():
        m = re.search(r'^#\s*(.+)$', req.read_text(encoding='utf-8'), re.M)
        if m:
            return f'{m.group(1).strip()} · {case_dir.name}'
    return case_dir.name


def judge_progress(src):
    """Turn run.log lines into the same percent/detail the live workflow reports."""
    from agent_workflow import judge_progress as convert
    tracker, out = {}, (2, '准备中')
    log = src / 'run.log'
    if log.is_file():
        for line in log.read_text(encoding='utf-8').splitlines():
            msg = line[9:] if re.match(r'\d\d:\d\d:\d\d ', line) else line
            if msg.startswith(('start case=', 'judge done', 'CRITIC', 'critic-only', 'OK', 'FAILED')):
                continue
            out = convert(msg, tracker)
    return {'percent': out[0], 'detail': out[1]}


def critic_progress(src):
    """Read the newest Critic turns from the shared call log for this case's window."""
    log = PROJ / 'outputs/critic_calls.jsonl'
    if not log.is_file():
        return None
    started = None
    run_log = (src / 'run.log').read_text(encoding='utf-8').splitlines() if (src / 'run.log').is_file() else []
    for line in run_log:
        if 'judge done' in line or 'critic-only' in line:
            started = line[:8]
    if not started:
        return None
    turns = 0
    for raw in log.read_text(encoding='utf-8').splitlines()[-400:]:
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        stage = row.get('stage') or ''
        at = (row.get('started_at') or '')
        if row.get('event') == 'start' and stage.startswith('critic_harness_') and at:
            local = datetime.fromisoformat(at).astimezone().strftime('%H:%M:%S')
            if local >= started:
                m = re.match(r'critic_harness_(\d+)', stage)
                if m:
                    turns = max(turns, int(m.group(1)))
    return {'percent': min(92, 4 + turns * 6), 'turn': turns, 'findings': [], 'finished': False}


# 本轮批量脚本开始补跑 Critic 的时间：早于它的 critic.json 来自旧代码，不算完成
RERUN_SINCE = datetime(2026, 12, 1, 9, 6, tzinfo=datetime.now().astimezone().tzinfo).timestamp()
RERUN = {'M37-1-qwen3.8-max', 'M32-5-claude-opus-5-5', 'M38-3-deepseek-v4.1-flash', 'M40-2-kimi-k3'}


def processes():
    import subprocess
    try:
        return subprocess.run(['/bin/ps', '-ax', '-o', 'command='], capture_output=True, text=True, timeout=3).stdout.splitlines()
    except Exception:
        return []


def rerunning(name, ps):
    return any(name in line and 'rerun_critic.py' in line for line in ps)


def judging(name, ps):
    return any(name in line and 'run_case.py' in line for line in ps)


def batch_alive(ps):
    return any('run_batch5.sh' in line for line in ps)


def critic_fresh(name, src):
    path = src / 'critic.json'
    if not path.is_file():
        return False
    return name not in RERUN or path.stat().st_mtime >= RERUN_SINCE


def sync_case(rel, ps):
    case_dir = CASES_ROOT / rel
    name = case_dir.name
    src = BATCH / name
    rid = hashlib.md5(f'case-batch-v23:{name}'.encode()).hexdigest()
    dst = RUNS / rid
    (dst / 'target').mkdir(parents=True, exist_ok=True)
    (dst / 'workflow').mkdir(exist_ok=True)
    title = title_of(case_dir)
    requirement = (case_dir / '生成输入.txt').read_text(encoding='utf-8') if (case_dir / '生成输入.txt').is_file() else ''
    if not (dst / 'target/index.html').is_file():
        shutil.copy2(case_dir / 'index.html', dst / 'target/index.html')
        if (case_dir / 'assets').is_dir():
            shutil.copytree(case_dir / 'assets', dst / 'target/assets', dirs_exist_ok=True)
    started = datetime.fromtimestamp((src / 'run.log').stat().st_mtime if (src / 'run.log').is_file() else time.time(),
                                     timezone.utc)
    first = (src / 'run.log').read_text(encoding='utf-8').splitlines()[0][:8] if (src / 'run.log').is_file() else None
    if first:
        today = datetime.now().astimezone()
        h, m, s = map(int, first.split(':'))
        started = today.replace(hour=h, minute=m, second=s, microsecond=0)
        if started > today:
            from datetime import timedelta
            started = started - timedelta(days=1)
    save(dst / 'context.json', {'inputId': name, 'name': title, 'requirement': requirement, 'task': '',
                                'agentWorkflow': 'judge-critic', 'model': 'qwen3.8-max',
                                'fileName': 'index.html', 'batch': True})
    job = read(dst / 'job.json', {}) or {}
    job.update(batchCase=name, mode='workflow', cancelled=False,
               startedAt=job.get('startedAt') or started.astimezone(timezone.utc).isoformat())
    save(dst / 'job.json', job)

    judge = read(src / 'judge-result.json')
    critic = read(src / 'critic.json')
    if judge:
        save(dst / 'workflow' / 'judge-result.json', judge)
        for png in src.glob('*.png'):
            if not (dst / png.name).is_file() or (dst / png.name).stat().st_size != png.stat().st_size:
                shutil.copy2(png, dst / png.name)
        manifest = read(src / 'bridge-manifest.json', {}) or {}
        save(dst / 'actions.json', manifest.get('actions', []))
    elif (dst / 'workflow' / 'judge-result.json').is_file():
        (dst / 'workflow' / 'judge-result.json').unlink()

    done = bool(critic and judge and critic_fresh(name, src) and not rerunning(name, ps))
    active = rerunning(name, ps) or judging(name, ps)
    queued = not done and not active and batch_alive(ps)
    job['batchQueued'] = queued
    save(dst / 'job.json', job)
    if done:
        evidence = read(src / 'critic-evidence.json', []) or []
        review = dict(critic)
        review.update(
            inputId=name, reviewId=rid, model=critic.get('model') or 'qwen3.8-max',
            reviewedAt=datetime.fromtimestamp((src / 'critic.json').stat().st_mtime, timezone.utc).isoformat(),
            evidenceCatalog=[{k: v for k, v in e.items() if k not in ('dataUrl', 'content')} for e in evidence],
            provenance='Judge 浏览器取证与判断 → Critic（designer-ui-critic-v2 2.3.0）',
            agentWorkflow={'version': 'judge-critic/1.3', 'runId': rid, 'order': ['judge', 'critic'],
                           'judgeResult': judge},
            coverage=judge.get('coverage', []),
            limitations=(critic.get('limitations') or []) + (judge.get('limitations') or []))
        save(dst / 'review.json', review)
        save(dst / 'status.json', {'status': 'draft_returned', 'model': review['model'], 'error': None})
        save(dst / 'progress.json', {'phase': 'completed', 'message': 'Judge → Critic 已完成。'})
        state = '已完成'
    else:
        for stale in ('review.json',):
            if (dst / stale).is_file():
                (dst / stale).unlink()
        save(dst / 'status.json', {'status': 'running', 'error': None})
        stage = 'critic' if judge else 'judge'
        jp = judge_progress(src) if stage == 'judge' and active else {'percent': 0, 'detail': '排队中'}
        save(dst / 'workflow' / 'progress.json',
             {'version': 'batch', 'stage': stage, 'status': 'running', **jp,
              'at': datetime.now(timezone.utc).isoformat()})
        cp = critic_progress(src) if judge and active else {'percent': 0, 'turn': 0, 'findings': [], 'finished': False}
        if judge:
            save(dst / 'critic-progress.json', cp or {'percent': 2, 'turn': 0, 'findings': [], 'finished': False})
        msg = ('排队中：等待批量脚本处理' if queued else
               'Critic 正在生成建议。' if judge else 'Judge 正在探索页面并评分。')
        save(dst / 'progress.json', {'phase': stage, 'message': msg})
        state = '排队中' if queued else ('Critic 生成中' if judge else 'Judge 评估中') if active else '未完成'

    return rid, title, state


def sync_all():
    RUNS.mkdir(parents=True, exist_ok=True)
    ps = processes()
    return [sync_case(rel, ps) for rel in CASES]


if __name__ == '__main__':
    watch = '--watch' in sys.argv
    while True:
        rows = sync_all()
        print(time.strftime('%H:%M:%S'), ' | '.join(f'{t.split(" · ")[-1]}: {s}' for _, t, s in rows), flush=True)
        if not watch or all(s == '已完成' for _, _, s in rows):
            break
        time.sleep(30)
