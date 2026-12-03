"""Bounded model calls for fast_review.

The provider sometimes stalls (one harness turn sat 1076 s; a 504 "decode
inter-token timeout" also occurred). Every call here gets an absolute wall-clock
deadline and a fresh connection on retry, instead of waiting out a 900 s read
timeout. Billing/credential failures still stop immediately.
"""
from __future__ import annotations

import os

from judge_engine.models import JudgeServiceUnavailable, QwenClient, call_with_deadline

CALL_DEADLINE = float(os.getenv("FAST_REVIEW_CALL_DEADLINE", "240"))
CALL_ATTEMPTS = int(os.getenv("FAST_REVIEW_CALL_ATTEMPTS", "3"))
READ_TIMEOUT = float(os.getenv("FAST_REVIEW_READ_TIMEOUT", "180"))
FATAL = ("欠费", "余额不足", "HTTP 401", "HTTP 403")


def client(out):
    return QwenClient(log_path=out / "model_calls.jsonl", timeout_seconds=READ_TIMEOUT)


def bounded_ask(llm, schema, instructions, content, *, stage, temperature=None,
                retries=2, deadline=CALL_DEADLINE, attempts=CALL_ATTEMPTS):
    content = [{k: v for k, v in part.items() if not k.startswith("_visual_")} for part in content]
    for n in range(attempts):
        try:
            return call_with_deadline(
                lambda: llm._ask_raw(schema, instructions, content, retries=retries,
                                     stage=stage if not n else f"{stage}_retry{n}",
                                     temperature=temperature),
                deadline, label=stage)
        except Exception as exc:  # stalls, 5xx and mid-stream provider errors are transient
            transient = isinstance(exc, JudgeServiceUnavailable) or type(exc).__name__ in (
                "APIError", "APIConnectionError", "APITimeoutError", "InternalServerError", "RemoteProtocolError")
            if not transient or n == attempts - 1 or any(k in str(exc) for k in FATAL):
                raise
            try:
                llm._reconnect()  # abandon the stalled connection
            except Exception:
                pass
