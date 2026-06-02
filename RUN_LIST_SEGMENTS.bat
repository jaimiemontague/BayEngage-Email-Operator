@echo off
title BayEngage - List All Segments and Their UUIDs
cd /d "%~dp0"
pip install requests -q
python bayengage_list_segments.py
