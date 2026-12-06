from agent_eg import context
from agent_eg.agent import run_agent
from agent_eg.log import get_logger
from agent_eg.memory import load_history, save_history


def print_delta(text: str):
    """流式回调：不换行、立刻输出"""
    print(text, end="", flush=True)


def confirm(name, args):
    print()
    answer = input(f"模型想执行 {name}，参数 {args}，允许吗？[y/n] ").strip().lower()
    return answer in ("y", "yes", "是")


def main():
    print("Welcome to the agent(input exit to quit)")
    print("--------------------------------------")
    logger = get_logger()
    history = load_history()
    try:
        while True:
            user_input = input("User: ").strip()
            if user_input in ("exit", "quit", "bye", "退出"):
                break
            elif user_input == "":
                continue
            try:
                history = context.compact(history)
                print("Agent: ", end="", flush=True)
                answer = run_agent(user_input, history, on_text=print_delta, on_confirm=confirm)
                print()
            except Exception as e:
                logger.error("运行出错: %s", e)
                continue
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": answer})
    finally:
        save_history(history)


if __name__ == "__main__":
    main()
