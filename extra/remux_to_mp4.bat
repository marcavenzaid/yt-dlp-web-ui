@echo off
rem Remuxes the MKV/WebM videos in a folder into MP4 when MP4 can hold their codecs.
rem Asks for the folder, lists what it would remux, and asks before changing anything.
cd /d "%~dp0.."
"venv\Scripts\python.exe" extra\remux_to_mp4.py %*
pause
