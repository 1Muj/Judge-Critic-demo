#!/bin/zsh
set -eu
DEMO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DEMO_DIR"
export CRITIC_REVIEW_WORKFLOW='judge-critic'
export CRITIC_PORT='8768'
exec ../.venv-agent-workflow/bin/python launch_judge_critic_demo.py
