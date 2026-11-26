@echo off
chcp 65001 >nul
title P&ID Markup Explorer - Subsystem & Hydrotest
cd /d "%~dp0"
echo ============================================================
echo   DANG KHOI DONG UNG DUNG TRA CUU P&ID (SUBSYSTEM & HYDROTEST)
echo   Trinh duyet se tu dong mo tai: http://127.0.0.1:8765
echo   (Giu cua so nay mo khi dang su dung ung dung)
echo ============================================================
python "%~dp0pid_app\server.py"
pause
