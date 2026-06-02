@echo off
:: This version is for Windows Task Scheduler — no pause at the end.
:: Output is automatically saved to the logs\ folder by the Python script.
cd /d "%~dp0"
python bayengage_cleanup.py
