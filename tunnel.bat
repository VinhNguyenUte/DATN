@echo off
echo ========================================================
echo   KHOI DONG CLOUDFLARE TUNNEL CHO FINANCE BACKEND
echo ========================================================
echo Dang ket noi den Cloudflare...
cloudflared.exe tunnel --url http://localhost:8000
pause
