"""Expose the real Judge -> Critic graph to LangSmith Studio / Agent Server.

The Agent Server supplies persistence. Importing the graph makes no model calls
and does not load credentials. A missing Judge stops the first node explicitly.
"""
import os
import hashlib
import json
from pathlib import Path
from typing import TypedDict
import uuid

from langgraph.config import get_config

from agent_workflow import build_graph, load_judge_adapter, WorkflowUnavailable
from review_contract import build_evidence, validate_generated_review


class StudioInput(TypedDict):
    payload: dict


def judge_run_dir(payload):
    """Keep completed Judge stages when the same Studio thread is resumed."""
    try:
        thread_id = get_config().get('configurable', {}).get('thread_id')
    except RuntimeError:
        return None
    if not thread_id:
        return None
    thread_id = str(uuid.UUID(str(thread_id)))
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]
    return Path(__file__).resolve().parent.parent / 'outputs/studio_judge_runs' / thread_id / fingerprint


def judge(payload, evidence):
    adapter = load_judge_adapter()
    import inspect
    if 'run_dir' in inspect.signature(adapter).parameters:
        return adapter(payload, evidence, run_dir=judge_run_dir(payload))
    return adapter(payload, evidence)


def critic(payload, evidence, judge_result):
    from server import call_model, load_model_config
    load_model_config()
    if not all(os.getenv(key) for key in ('CRITIC_API_KEY', 'CRITIC_BASE_URL', 'CRITIC_MODEL')):
        raise WorkflowUnavailable('Critic 模型接口尚未配置')
    return validate_generated_review(call_model(payload, evidence, judge_result=judge_result), evidence)


graph = build_graph(judge, critic, checkpointer=None,
                    evidence_builder=build_evidence, input_schema=StudioInput)
