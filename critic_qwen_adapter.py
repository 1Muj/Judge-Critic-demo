"""Run Critic through the Judge transport while retaining the Critic contract."""
import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from agent_workflow import WorkflowUnavailable
from judge_engine.models import (QwenClient, JudgeServiceUnavailable,
                                 call_with_deadline, critic_temperature)


class CriticResponse(BaseModel):
    # Detailed evidence and scoring validation remains in review_contract.
    model_config = ConfigDict(extra='allow')
    schemaVersion: Literal['critic-review/1.0']
    scores: list[dict]
    issues: list[dict]


def call_judge_model_critic(instructions, content, *, stage='critic'):
    """One finished JSON object, with a bounded deadline and bounded retries.

    A streamed response could stall for tens of minutes on large pages, and the
    HTTP client timeout proved unreliable: a 300s read timeout once let a request
    sit for 900s+. Each attempt therefore runs inside an absolute deadline, and a
    few attempts are allowed because the provider has been observed to fail a
    30k-character request while a 60k-character one succeeded seconds later.
    Billing rejections are permanent and are never retried.
    """
    log_path = os.getenv('UI_JUDGE_CRITIC_LOG',
                         str(Path(__file__).with_name('outputs') / 'critic_calls.jsonl'))
    # Generation dominates: a 50k-token critic prompt has been measured at ~100s
    # just for prefill, and the JSON answer can run to 10k tokens, so a 300s
    # ceiling cut real reviews off mid-answer. The HTTP read timeout and the
    # wall-clock guard must not fight each other: the guard is derived from the
    # read timeout so it always fires second and reports the actionable cause.
    read_timeout = float(os.getenv('UI_JUDGE_CRITIC_TIMEOUT', '900'))
    deadline = float(os.getenv('UI_JUDGE_CRITIC_DEADLINE', str(read_timeout + 60)))
    attempts = max(1, int(os.getenv('UI_JUDGE_CRITIC_ATTEMPTS', '3')))
    last = None
    for attempt in range(1, attempts + 1):
        client = QwenClient(
            model=os.environ['CRITIC_MODEL'],
            max_output_tokens=int(os.getenv('UI_JUDGE_CRITIC_MAX_TOKENS', '10000')),
            streaming=False, log_path=log_path, timeout_seconds=read_timeout)
        client.own_deadline = True
        try:
            answer = call_with_deadline(
                lambda: client.ask(CriticResponse, instructions, content, stage=stage,
                                   temperature=critic_temperature()),
                deadline, label='Critic 生成')
            return answer.model_dump()
        except JudgeServiceUnavailable as exc:
            last = exc
            if '欠费' in str(exc) or '余额不足' in str(exc):
                raise WorkflowUnavailable(str(exc).replace('Judge', 'Critic')) from None
            if attempt < attempts:
                time.sleep(min(5 * attempt, 20))
        finally:
            client.close()
    raise WorkflowUnavailable(str(last).replace('Judge', 'Critic')) from None


def critic_turn_asker():
    """One bounded model call per harness turn, sharing a single client.

    Returns (ask, close). `ask` matches the signature CriticHarness expects:
    ask(schema, instructions, content, stage) -> validated pydantic object.
    Each turn keeps its own deadline so a stalled turn cannot consume the whole
    review budget, while the client is reused to avoid rebuilding TLS state.
    """
    log_path = os.getenv('UI_JUDGE_CRITIC_LOG',
                         str(Path(__file__).with_name('outputs') / 'critic_calls.jsonl'))
    streaming = os.getenv('UI_JUDGE_CRITIC_STREAM', '1').strip().lower() not in ('0', 'false', 'no', 'off')
    if streaming:
        # Measured on 122 harness turns: every failure was a non-streamed request that
        # sat silent until the 900s read timeout, and the abandoned request kept running
        # while the retry started. Streaming lets a stall be detected by missing output
        # and the connection be closed before retrying.
        first_token = float(os.getenv('UI_JUDGE_CRITIC_FIRST_TOKEN_SECONDS', '180'))
        idle = float(os.getenv('UI_JUDGE_CRITIC_IDLE_SECONDS', '60'))
        total = float(os.getenv('UI_JUDGE_CRITIC_TURN_TOTAL_SECONDS', '420'))
        read_timeout = first_token  # also bounds a socket that sends nothing at all
        per_turn = float(os.getenv('UI_JUDGE_CRITIC_HARNESS_TURN_DEADLINE', str(total + 60)))
    else:
        read_timeout = float(os.getenv('UI_JUDGE_CRITIC_TIMEOUT', '900'))
        per_turn = float(os.getenv('UI_JUDGE_CRITIC_HARNESS_TURN_DEADLINE', '420'))
    client = QwenClient(
        model=os.environ['CRITIC_MODEL'],
        max_output_tokens=int(os.getenv('UI_JUDGE_CRITIC_MAX_TOKENS', '10000')),
        streaming=streaming, log_path=log_path, timeout_seconds=read_timeout)
    if streaming:
        client.stream_first_token_seconds, client.stream_idle_seconds, client.stream_total_seconds = (
            first_token, idle, total)
    # 每轮已经有自己的截止时间；挂起时由 harness 的轮次重试接手
    client.own_deadline = True

    def ask(schema, instructions, content, stage='critic_harness'):
        return call_with_deadline(
            lambda: client.ask(schema, instructions, content, stage=stage,
                               temperature=critic_temperature()),
            per_turn, label=f'Critic {stage}')

    return ask, client.close
