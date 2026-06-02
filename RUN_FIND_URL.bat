@echo off
title BayEngage - Find Correct API URL
pip install requests -q
cd /d "%~dp0"
python bayengage_find_url.py
