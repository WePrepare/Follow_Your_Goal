@echo off
REM ============================================================
REM  M22 - Follow Your Goal, on its own.
REM
REM  This module's services only (PORTS.txt: API 8122, web 5222).
REM  It reads M04 for the concept graph and mastery (a snapshot
REM  stands in when M04 is down), and M01, M03, M05, M06 and M02
REM  for evidence and questions; every one is optional.
REM
REM  Usage:  start_follow_your_goal.bat          launch M22
REM          start_follow_your_goal.bat -Check   verify prerequisites only
REM ============================================================

cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\launch.ps1" -Only m22 -Title "M22 - Follow Your Goal" %*
