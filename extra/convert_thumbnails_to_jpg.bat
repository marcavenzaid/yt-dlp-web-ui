@echo off
rem Converts the embedded thumbnails of the videos in a folder to JPG.
rem Asks for the folder, lists what it would convert, and asks before changing anything.
cd /d "%~dp0.."
"venv\Scripts\python.exe" extra\convert_thumbnails_to_jpg.py %*
pause
