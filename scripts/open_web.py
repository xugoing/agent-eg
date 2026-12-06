"""启动 Web 服务并打开浏览器。

用法：
    uv run python scripts/open_web.py                 # 启动服务 + 打开浏览器
    uv run python scripts/open_web.py --no-browser    # 只启动服务
    uv run python scripts/open_web.py --port 8001     # 换端口

行为：
- 如果端口上已经有服务在跑，直接打开浏览器，不重复启动
- 否则启动 uvicorn，等它真正能响应（首次含模型预热，约 20 秒）再打开
- Ctrl+C 停止服务
"""

import argparse
import subprocess
import sys
import time
import urllib.request
import webbrowser


def is_up(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def wait_until_up(url: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_up(url):
            return True
        time.sleep(0.5)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 agent-eg Web 服务并打开浏览器")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="只启动服务，不打开浏览器")
    parser.add_argument("--timeout", type=float, default=180, help="等待服务就绪的秒数")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}/"

    if is_up(url):
        print(f"服务已在运行：{url}")
        if not args.no_browser:
            webbrowser.open(url)
        return

    print("启动服务中（首次会加载模型，约 20 秒）...")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "agent_eg.server:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ]
    )

    try:
        if not wait_until_up(url, args.timeout):
            print("服务启动超时，请检查端口是否被占用。", file=sys.stderr)
            proc.terminate()
            sys.exit(1)

        print(f"服务已就绪：{url}")
        if not args.no_browser:
            webbrowser.open(url)
            print("已打开浏览器。按 Ctrl+C 停止服务。")
        proc.wait()
    except KeyboardInterrupt:
        print("\n停止服务...")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
