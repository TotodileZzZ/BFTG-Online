@echo off
REM Desfaz o redirecionamento: a Steam volta a falar com a nWay real.
REM Rodar como ADMINISTRADOR.
set HOSTS=%WINDIR%\System32\drivers\etc\hosts
findstr /v /C:"nwayplay.io" "%HOSTS%" > "%TEMP%\hosts_bftg.tmp"
copy /Y "%TEMP%\hosts_bftg.tmp" "%HOSTS%" >nul
del "%TEMP%\hosts_bftg.tmp" >nul 2>&1
ipconfig /flushdns >nul
echo.
echo  OK - removido. A Steam voltou a falar com a nWay real.
echo.
pause
