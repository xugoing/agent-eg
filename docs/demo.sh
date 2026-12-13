#!/usr/bin/env bash
# 自动演示：在临时目录里运行，不污染项目的 notes.txt / history.json
set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DEMO_DIR="$(mktemp -d)"
cd "$DEMO_DIR"

echo "演示目录：$DEMO_DIR"
echo "======================== 第一次会话 ========================"

uv run --project "$PROJECT_DIR" python -m agent_eg.main <<'EOF'
我现在在哪个城市？这里天气怎么样？
把刚才查到的位置和天气记到笔记里
我之前记了什么？
exit
EOF

echo ""
echo "======================== 重启后 ========================"

uv run --project "$PROJECT_DIR" python -m agent_eg.main <<'EOF'
我之前记了什么？
exit
EOF

echo ""
echo "演示结束。临时目录：$DEMO_DIR"
