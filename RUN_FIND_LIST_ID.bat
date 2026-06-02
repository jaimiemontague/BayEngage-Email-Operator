@echo off
title BayEngage - Find Unengaged Segment ID
cd /d "%~dp0"
pip install requests -q
python bayengage_find_list_id.py
