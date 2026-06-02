@echo off
title BayEngage - Unengaged Contact Cleanup
cd /d "%~dp0"
pip install requests -q
python bayengage_cleanup.py
pause
