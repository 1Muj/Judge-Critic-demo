#!/bin/zsh
set -eu
DEMO_DIR="$(cd "$(dirname "$0")" && pwd)"
AGENT_ENV="$DEMO_DIR/../.venv-agent-workflow"
if [[ ! -x "$AGENT_ENV/bin/langgraph" ]]; then
  print '请先安装 requirements-studio.txt 到 .venv-agent-workflow 环境。'
  exit 1
fi
cd "$DEMO_DIR"
# The graph is served locally. Cloud tracing requires a separately configured key.
export LANGSMITH_TRACING="${LANGSMITH_TRACING:-false}"
export LANGSMITH_AGENT_ID='ui-review-judge-critic'
export LANGSMITH_AGENT_ENVIRONMENT='local'
# The supplied Judge uses Playwright's synchronous API in a node worker thread.
exec "$AGENT_ENV/bin/langgraph" dev --host 127.0.0.1 --port 2024 --allow-blocking
