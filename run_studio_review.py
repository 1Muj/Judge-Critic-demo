"""Submit a backend review to the same Agent Server used by Studio."""
import argparse
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from review_contract import build_evidence


def request(server, path, data=None):
    body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
    req = urllib.request.Request(server + path, data=body,
                                 headers={'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=15) as response:
        return json.load(response)


def save(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def wait_for_review(server, info, folder):
    previous = None
    failures = 0
    base = '/threads/' + info['threadId']
    while True:
        try:
            run = request(server, base + '/runs/' + info['runId'])
            state = request(server, base + '/state')
            failures = 0
        except (urllib.error.URLError, TimeoutError):
            failures += 1
            if failures >= 3:
                raise RuntimeError('连续三次无法读取运行状态；任务可能仍在后台运行，请通过保存的 Studio 链接检查。')
            time.sleep(5)
            continue
        values = state.get('values') or {}
        status = run['status']
        phase = status if status != 'running' else 'Critic 正在评审' if values.get('judge_result') else 'Judge 正在取证和判断'
        if phase != previous:
            print(phase, flush=True)
            previous = phase
        info['status'] = status
        save(folder / 'submission.json', info)
        if status not in ('pending', 'running'):
            for key in ('judge_result', 'critic_result'):
                if values.get(key):
                    save(folder / (key.replace('_', '-') + '.json'), values[key])
            if status != 'success':
                errors = [task['error'] for task in state.get('tasks', []) if task.get('error')]
                save(folder / 'failure.json', {'status': status, 'errors': errors})
                raise RuntimeError('本次评审未成功完成，原因已保存到 failure.json；可在 Studio 查看，不会自动重新调用模型。')
            print('Judge → Critic 已完成，两个节点的结果已保存：' + str(folder), flush=True)
            return
        time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description='直接从后端运行 Judge → Critic，并生成同一次运行的 Studio 链接')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--html', type=Path, help='已有 HTML 文件')
    source.add_argument('--input', type=Path, help='完整 Studio JSON 或仅 payload 的 JSON')
    parser.add_argument('--prompt-file', type=Path, help='原始需求文本；与 --html 配合使用')
    parser.add_argument('--server', default='http://127.0.0.1:2024')
    parser.add_argument('--wait', action='store_true', help='在终端等待完成并保存最终结果')
    parser.add_argument('--validate-only', action='store_true', help='仅校验文件，不连接后端或调用模型')
    args = parser.parse_args()
    if args.prompt_file and not args.html:
        parser.error('--prompt-file 需要配合 --html')
    try:
        if args.input:
            data = json.loads(args.input.read_text(encoding='utf-8'))
            payload = data.get('payload', data) if isinstance(data, dict) else None
        else:
            payload = {'schemaVersion': 'critic-review/1.0', 'inputId': args.html.stem + '-' + uuid.uuid4().hex[:8],
                       'type': 'html', 'html': args.html.read_text(encoding='utf-8'),
                       'generationPrompt': args.prompt_file.read_text(encoding='utf-8') if args.prompt_file else ''}
        if not isinstance(payload, dict):
            raise ValueError('输入必须是页面 JSON 对象')
        build_evidence(payload)
        if payload.get('type') != 'html':
            raise ValueError('当前 Judge 需要 HTML 页面')
        if args.validate_only:
            print('输入校验通过；未提交任务，未调用模型。')
            return
        server = args.server.rstrip('/')
        request(server, '/ok')
        assistants = request(server, '/assistants/search', {})
        assistant = next((item for item in assistants if item['graph_id'] == 'judge_critic'), None)
        if not assistant:
            raise RuntimeError('服务未加载 judge_critic，请检查 langgraph.json。')
        thread = request(server, '/threads', {'metadata': {'name': 'Judge → Critic · ' + payload['inputId']}})
        thread_id = str(uuid.UUID(thread['thread_id']))
        folder = Path(__file__).resolve().parent.parent / 'outputs/studio_backend_runs' / thread_id
        folder.mkdir(parents=True, mode=0o700)
        url = 'https://smith.langchain.com/studio/?' + urllib.parse.urlencode(
            {'baseUrl': server, 'threadId': thread_id, 'assistantId': assistant['assistant_id']})
        info = {'threadId': thread_id, 'inputId': payload['inputId'], 'server': server,
                'studioUrl': url, 'status': 'created'}
        save(folder / 'submission.json', info)
        run = request(server, '/threads/' + thread_id + '/runs',
                      {'assistant_id': assistant['assistant_id'], 'input': {'payload': payload},
                       'multitask_strategy': 'reject'})
        info.update(runId=run['run_id'], status=run['status'])
        save(folder / 'submission.json', info)
        print('已提交后台评审：' + info['runId'], flush=True)
        print('同一次运行的 Studio 记录：\n' + url, flush=True)
        print('本地记录：' + str(folder / 'submission.json'), flush=True)
        if args.wait:
            wait_for_review(server, info, folder)
    except KeyboardInterrupt:
        print('\n已退出终端等待；已提交的评审仍在后台运行，请用上方 Studio 链接查看。')
        raise SystemExit(130)
    except urllib.error.HTTPError as exc:
        parser.exit(1, f'后端接口返回 HTTP {exc.code}；未自动重试提交，请检查服务和已有运行记录。\n')
    except (urllib.error.URLError, TimeoutError):
        parser.exit(1, '无法连接后端。请先运行「启动LangSmith流程图.command」。若提交阶段断开，请先检查已有记录，避免重复提交。\n')
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
