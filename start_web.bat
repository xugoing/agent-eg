@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 agent-eg Web 服务...
uv run python scripts\open_web.py %*
if errorlevel 1 pause
