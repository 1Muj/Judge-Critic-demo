"""Run/resume the two-node workflow using a saved demo request, without browser actions."""
import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='Judge → Critic（先判断，再生成评论）')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--input', type=Path, help='与 /api/critic 相同的请求 JSON')
    group.add_argument('--resume', type=Path, help='恢复工作流目录，复用已完成的 Judge')
    parser.add_argument('--output', type=Path, help='新任务输出目录，必须尚不存在')
    args = parser.parse_args()
    if args.resume and args.output:
        parser.error('--resume 不能与 --output 同用')
    from agent_workflow import run_demo_workflow
    from review_contract import build_evidence
    from server import call_model, load_model_config
    load_model_config()
    if not all(os.getenv(key) for key in ('CRITIC_API_KEY', 'CRITIC_BASE_URL', 'CRITIC_MODEL')):
        parser.error('请先配置 Critic 模型接口，未启动 Judge，也未调用模型')
    if args.resume:
        saved = json.loads((args.resume / 'input.json').read_text(encoding='utf-8'))
        payload, evidence = saved['payload'], saved['evidence']
    else:
        payload = json.loads(args.input.read_text(encoding='utf-8'))
        evidence = build_evidence(payload)
    result = run_demo_workflow(payload, evidence, call_model,
                               run_dir=args.resume or args.output, resume=bool(args.resume))
    print(json.dumps({'runId': result['runId'], 'order': result['order'], 'status': 'completed'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
