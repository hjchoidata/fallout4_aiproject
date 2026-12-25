@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set PY=%USERPROFILE%\miniconda3\python.exe
if not exist "%PY%" set PY=python
echo === rules only ===
"%PY%" tests\eval_guard.py --mode rules
echo.
echo === rules + critic (qwen2.5:3b) ===
"%PY%" tests\eval_guard.py --mode full
echo.
echo === rules + critic (nemotron-3-nano:4b) ===
"%PY%" tests\eval_guard.py --mode full --critic nemotron-3-nano:4b
echo.
pause
