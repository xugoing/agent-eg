"""批量运行评测任务，统计 agent 的表现。

用法：
    uv run python -m evals.run_eval                 # 跑全部任务
    uv run python -m evals.run_eval --only calc_basic
    uv run python -m evals.run_eval --repeat 3       # 每个任务跑 3 次，测稳定性

每个任务在独立的环境里跑：
- 笔记文件用临时文件，不影响项目的 notes.txt
- 历史从空开始，任务之间互不干扰

指标：
- 通过率   ：所有断言都满足的任务占比
- 工具调用 ：实际调了哪些工具
- 轮数     ：调用了几次 LLM（含工具调用的中间轮）
- 耗时     ：该任务的总耗时
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
from pathlib import Path

from agent_eg import agent, llm, tools
from evals.tasks import TASKS


def run_task(task: dict, notes_file: str) -> dict:
    """跑一个任务，返回答案、工具调用记录、轮数、耗时"""
    tools.NOTES_FILE = notes_file

    calls: list[dict] = []
    chat_count = 0
    original_call_tool = tools.call_tool
    original_chat = llm.chat

    # 埋点：包一层，记录每次工具调用
    def spy_call_tool(name, arguments):
        calls.append({"name": name, "arguments": arguments})
        return original_call_tool(name, arguments)

    # 埋点：数一次 LLM 调用
    def counting_chat(*args, **kwargs):
        nonlocal chat_count
        chat_count += 1
        return original_chat(*args, **kwargs)

    tools.call_tool = spy_call_tool
    llm.chat = counting_chat

    history: list[dict] = []
    answers: list[str] = []
    error = None
    started = time.perf_counter()

    try:
        for user_input in task["inputs"]:
            # 评测是无人值守的：显式批准危险工具，而不是依赖默认放行
            answers.append(
                agent.run_agent(
                    user_input, history, on_confirm=lambda name, args: True
                )
            )
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": answers[-1]})
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    finally:
        tools.call_tool = original_call_tool
        llm.chat = original_chat
        elapsed = time.perf_counter() - started

    return {
        "id": task["id"],
        "answer": answers[-1] if answers else "",
        "calls": calls,
        "rounds": chat_count,
        "seconds": round(elapsed, 2),
        "error": error,
    }


def check_task(task: dict, result: dict) -> list[str]:
    """按任务里的断言检查结果，返回失败原因列表（空列表 = 通过）"""
    failures = []

    if result["error"]:
        return [f"运行出错：{result['error']}"]

    if not result["answer"].strip():
        failures.append("答案为空")

    called = [c["name"] for c in result["calls"]]

    for name in task.get("expected_tools", []):
        if name not in called:
            failures.append(f"缺少工具调用：{name}（实际：{called or '无'}）")

    for name, count in task.get("tool_call_counts", {}).items():
        actual = called.count(name)
        if actual < count:
            failures.append(f"工具 {name} 调用了 {actual} 次，期望至少 {count} 次")

    for name in task.get("forbidden_tools", []):
        if name in called:
            failures.append(f"不该调用工具：{name}")

    for text in task.get("answer_contains", []):
        if text not in result["answer"]:
            failures.append(f"答案缺少「{text}」")

    pattern = task.get("answer_regex")
    if pattern and not re.search(pattern, result["answer"]):
        failures.append(f"答案不匹配正则 /{pattern}/")

    return failures


def print_report(results: list[dict]) -> None:
    print()
    print(f"{'任务':<30}{'结果':<6}{'工具':<44}{'轮数':<6}{'耗时'}")
    print("-" * 100)
    for r in results:
        called = ", ".join(c["name"] for c in r["calls"]) or "-"
        if r.get("runs", 1) == 1:
            mark = "PASS" if r["passed"] else "FAIL"
        else:
            mark = f"{r['passes']}/{r['runs']}"
        print(f"{r['id']:<30}{mark:<6}{called:<44}{r['rounds']:<6}{r['seconds']}s")

    passed = sum(1 for r in results if r["passed"])
    total_runs = sum(r.get("runs", 1) for r in results)
    total_passes = sum(r.get("passes", int(r["passed"])) for r in results)
    total_rounds = sum(r["rounds"] for r in results)
    total_seconds = sum(r["seconds"] for r in results)
    total_calls = sum(len(r["calls"]) for r in results)
    extra = sum(len(r.get("extra_tools", [])) for r in results)

    print(f"\n稳定通过的任务：{passed}/{len(results)} ({passed / len(results):.0%})")
    if total_runs > len(results):
        print(
            f"单次通过率：{total_passes}/{total_runs} ({total_passes / total_runs:.0%})"
        )
    print(f"平均轮数：{total_rounds / len(results):.1f}")
    print(f"平均耗时：{total_seconds / len(results):.1f}s")
    print(f"工具调用总数：{total_calls}")
    print(f"多余的工具调用：{extra} 次")

    failed = [r for r in results if not r["passed"]]
    if failed:
        print("\n失败详情：")
        for r in failed:
            print(f"\n[{r['id']}]")
            for reason in r["failures"]:
                print(f"  - {reason}")
            answer = r["answer"].replace("\n", " ")
            print(f"  答案：{answer[:200]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="运行 agent 评测")
    parser.add_argument("--only", help="只跑指定 id 的任务，多个用逗号分隔")
    parser.add_argument(
        "--repeat", type=int, default=1, help="每个任务重复跑几次（默认 1）"
    )
    args = parser.parse_args()

    wanted = set(args.only.split(",")) if args.only else None
    tasks = [t for t in TASKS if not wanted or t["id"] in wanted]
    if not tasks:
        print(f"没有找到任务：{args.only}")
        return

    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for task in tasks:
            print(f"运行 {task['id']} ...", end=" ", flush=True)

            runs = []
            for i in range(args.repeat):
                # 每次运行用独立的笔记文件，互不干扰
                notes_file = str(Path(tmp) / f"{task['id']}_{i}.txt")
                r = run_task(task, notes_file)
                r["failures"] = check_task(task, r)
                r["passed"] = not r["failures"]
                runs.append(r)

            # 展示结果：有失败时展示第一次失败的那次，方便排查；
            # 全部通过时展示最后一次。
            failed_run = next((r for r in runs if not r["passed"]), None)
            result = failed_run or runs[-1]
            result["passes"] = sum(1 for r in runs if r["passed"])
            result["runs"] = len(runs)
            result["passed"] = result["passes"] == result["runs"]

            # 统计「多余的工具调用」：只在任务明确声明 expected_tools 时才有意义
            expected = set(task.get("expected_tools", []))
            if expected:
                called = [c["name"] for c in result["calls"]]
                result["extra_tools"] = [n for n in called if n not in expected]
            else:
                result["extra_tools"] = []

            results.append(result)
            if args.repeat == 1:
                print("PASS" if result["passed"] else "FAIL")
            else:
                print(f"{result['passes']}/{result['runs']}")

    print_report(results)

    report_path = Path("evals/report.json")
    report_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n详细结果已写入 {report_path}")


if __name__ == "__main__":
    main()
