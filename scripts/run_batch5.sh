#!/bin/bash
# 4 个已完成 Judge 的案例只补跑 Critic；M36-1 从检查点继续完整运行。
cd /Users/muj666/Documents/AI-UI/critic-demo-20261104
B=/Users/muj666/Documents/deepseek-harness/default-workspace/cases_zip/未命名文件夹
for c in 11.24-50个-1/M37-1-qwen3.8-max 11.24-50个-2/M32-5-claude-opus-5-5 11.24-50个-1/M38-3-deepseek-v4.1-flash 11.24-50个-1/M40-2-kimi-k3; do
  name=$(basename "$c")
  echo "=== $(date +%H:%M:%S) critic-only $name"
  ../.venv-agent-workflow/bin/python scripts/rerun_critic.py "$B/$c" > "/tmp/batch5-$name-critic.log" 2>&1
  echo "=== $(date +%H:%M:%S) end $name exit=$?"
done
echo "=== $(date +%H:%M:%S) start M36-1-gpt-6.1-sol"
../.venv-agent-workflow/bin/python scripts/run_case.py "$B/11.24-50个-1/M36-1-gpt-6.1-sol" > /tmp/batch5-M36-1-gpt-6.1-sol.log 2>&1
echo "=== $(date +%H:%M:%S) end M36-1-gpt-6.1-sol exit=$?"
echo "=== ALL DONE $(date +%H:%M:%S)"
