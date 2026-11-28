@echo off
cd /d "%~dp0"
python -m lead_agent run >> agent.log 2>&1
