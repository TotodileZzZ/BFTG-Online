@echo off
REM Aponta a Steam (neste PC) pro PROXY DE CAPTURA no proprio PC (192.168.3.9),
REM que repassa pra nWay real e grava o trafego (pra capturar o ranqueado).
REM Rodar como ADMINISTRADOR. Depois use desapontar_steam.cmd (ou aponte de novo pro notebook).
set HOSTS=%WINDIR%\System32\drivers\etc\hosts
findstr /v /C:"nwayplay.io" "%HOSTS%" > "%TEMP%\hosts_bftg.tmp"
copy /Y "%TEMP%\hosts_bftg.tmp" "%HOSTS%" >nul
del "%TEMP%\hosts_bftg.tmp" >nul 2>&1
echo 192.168.3.9 lobby.nwayplay.io>>"%HOSTS%"
echo 192.168.3.9 message.nwayplay.io>>"%HOSTS%"
ipconfig /flushdns >nul
echo.
echo  OK - a Steam agora passa pelo proxy de captura (192.168.3.9 -^> nWay real).
findstr /C:"nwayplay.io" "%HOSTS%"
echo.
pause
