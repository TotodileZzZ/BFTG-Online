@echo off
REM Desfaz o apontar_steam_gravar_login.cmd. Rodar como ADMINISTRADOR.
set HOSTS=%WINDIR%\System32\drivers\etc\hosts
findstr /v /C:"prod.prcon.nwaygames.com" /C:"api.nwayplay.io" "%HOSTS%" > "%TEMP%\hosts_bftg.tmp"
copy /Y "%TEMP%\hosts_bftg.tmp" "%HOSTS%" >nul || (echo ERRO: rode como administrador & pause & exit /b 1)
ipconfig /flushdns >nul
echo.
echo  OK - o login voltou ao caminho normal.
echo.
pause
